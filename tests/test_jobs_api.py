"""T-103 · Hecho cuando: un job de prueba emite progreso por ``/jobs/{id}/events``."""
import json

from tests.conftest import TOKEN

AUTH = {"Authorization": f"Bearer {TOKEN}"}


def read_events(client, job_id: str) -> list[tuple[str, dict]]:
    events, name = [], None
    with client.stream("GET", f"/jobs/{job_id}/events?token={TOKEN}") as r:
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/event-stream")
        for line in r.iter_lines():
            if line.startswith("event: "):
                name = line[7:]
            elif line.startswith("data: "):
                events.append((name, json.loads(line[6:])))
    return events


def test_selftest_emite_progreso_por_sse(client):
    # ~2 s: deja margen a que el cliente de test se conecte mientras el job aún avanza.
    job = client.post("/jobs/selftest", json={"steps": 20, "delay": 0.1}, headers=AUTH).json()
    events = read_events(client, job["id"])
    progresos = [e["progress"] for name, e in events if name == "progress"]
    assert progresos == sorted(progresos)           # nunca retrocede
    assert len(progresos) >= 3                      # se ven pasos intermedios
    name, final = events[-1]
    assert name == "end" and final["status"] == "DONE" and final["progress"] == 1.0


def test_consultar_y_listar_jobs(client):
    job = client.post("/jobs/selftest", json={"steps": 1, "delay": 0}, headers=AUTH).json()
    read_events(client, job["id"])
    assert client.get(f"/jobs/{job['id']}", headers=AUTH).json()["status"] == "DONE"
    assert job["id"] in [j["id"] for j in client.get("/jobs", headers=AUTH).json()]


def test_cancelar_por_api(client):
    job = client.post("/jobs/selftest", json={"steps": 100, "delay": 0.05}, headers=AUTH).json()
    r = client.post(f"/jobs/{job['id']}/cancel", headers=AUTH)
    assert r.status_code == 202
    name, final = read_events(client, job["id"])[-1]
    assert name == "end" and final["status"] == "CANCELLED"
    assert client.post(f"/jobs/{job['id']}/cancel", headers=AUTH).status_code == 409


def test_job_inexistente_404(client):
    assert client.get("/jobs/nada", headers=AUTH).status_code == 404
    assert client.get(f"/jobs/nada/events?token={TOKEN}").status_code == 404


def test_eventos_sin_token_401(client):
    job = client.post("/jobs/selftest", json={"steps": 1, "delay": 0}, headers=AUTH).json()
    assert client.get(f"/jobs/{job['id']}/events").status_code == 401


def test_parametros_fuera_de_rango_422(client):
    assert client.post("/jobs/selftest", json={"steps": 0}, headers=AUTH).status_code == 422


def test_al_arrancar_marca_interrumpidos(settings):
    from cribaengine.api.app import create_app
    from cribaengine.core.db import Database
    from cribaengine.core.models import JobStatus
    from cribaengine.core.repositories import JobRepository

    db = Database(settings.db_path)
    db.migrate()
    repo = JobRepository(db)
    job = repo.create("selftest")
    job.status = JobStatus.RUNNING
    repo.save(job)
    create_app(settings)
    assert repo.get(job.id).status is JobStatus.FAILED
