"""T-103 / T-008: un trabajo de prueba emite su avance por ``/api/v1/trabajos/{id}/eventos``."""
import json

from tests.conftest import TOKEN

AUTH = {"Authorization": f"Bearer {TOKEN}"}
BASE = "/api/v1/trabajos"


def leer_eventos(client, trabajo_id: str) -> list[tuple[str, dict]]:
    eventos, nombre = [], None
    with client.stream("GET", f"{BASE}/{trabajo_id}/eventos?token={TOKEN}") as r:
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/event-stream")
        for linea in r.iter_lines():
            if linea.startswith("event: "):
                nombre = linea[7:]
            elif linea.startswith("data: "):
                eventos.append((nombre, json.loads(linea[6:])))
    return eventos


def test_prueba_emite_avance_por_sse(client):
    # ~2 s: deja margen a que el cliente de test se conecte mientras el trabajo aún avanza.
    t = client.post(f"{BASE}/prueba", json={"pasos": 20, "espera": 0.1}, headers=AUTH).json()
    eventos = leer_eventos(client, t["id"])
    avances = [e["avance"] for nombre, e in eventos if nombre == "trabajo.avance"]
    assert avances == sorted(avances)
    assert len(avances) >= 3
    nombre, final = eventos[-1]
    assert nombre == "trabajo.terminado" and final["estado"] == "terminado" and final["avance"] == 1.0


def test_consultar_y_listar(client):
    t = client.post(f"{BASE}/prueba", json={"pasos": 1, "espera": 0}, headers=AUTH).json()
    leer_eventos(client, t["id"])
    consultado = client.get(f"{BASE}/{t['id']}", headers=AUTH).json()
    assert consultado["estado"] == "terminado" and consultado["tipo"] == "selftest"
    assert t["id"] in [x["id"] for x in client.get(BASE, headers=AUTH).json()]


def test_cancelar(client):
    t = client.post(f"{BASE}/prueba", json={"pasos": 100, "espera": 0.05}, headers=AUTH).json()
    r = client.post(f"{BASE}/{t['id']}/cancelar", headers=AUTH)
    assert r.status_code == 202 and "cancelacion_pedida" in r.json()
    nombre, final = leer_eventos(client, t["id"])[-1]
    assert nombre == "trabajo.terminado" and final["estado"] == "cancelado"
    r = client.post(f"{BASE}/{t['id']}/cancelar", headers=AUTH)
    assert r.status_code == 409 and r.json()["codigo"] == "trabajo_terminado"


def test_trabajo_inexistente_404(client):
    r = client.get(f"{BASE}/nada", headers=AUTH)
    assert r.status_code == 404 and r.json() == {"codigo": "trabajo_no_encontrado",
                                                 "mensaje": "No existe ese trabajo"}
    assert client.get(f"{BASE}/nada/eventos?token={TOKEN}").status_code == 404


def test_eventos_sin_token_401(client):
    t = client.post(f"{BASE}/prueba", json={"pasos": 1, "espera": 0}, headers=AUTH).json()
    assert client.get(f"{BASE}/{t['id']}/eventos").status_code == 401


def test_parametros_fuera_de_rango_422(client):
    r = client.post(f"{BASE}/prueba", json={"pasos": 0}, headers=AUTH)
    assert r.status_code == 422 and "pasos" in r.json()["mensaje"]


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
