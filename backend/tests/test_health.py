"""T-101 · Hecho cuando: ``/health`` responde y sin token devuelve 401."""
from photonlocal import __version__
from tests.conftest import TOKEN


def test_health_con_token(client):
    r = client.get("/health", headers={"Authorization": f"Bearer {TOKEN}"})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["version"] == __version__


def test_health_sin_token_401(client):
    r = client.get("/health")
    assert r.status_code == 401
    assert r.headers["www-authenticate"] == "Bearer"


def test_health_token_incorrecto_401(client):
    assert client.get("/health", headers={"Authorization": "Bearer otro"}).status_code == 401


def test_health_token_en_query_para_sse(client):
    assert client.get(f"/health?token={TOKEN}").status_code == 200


def test_sin_documentacion_publica(client):
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404


def test_cors_preflight_desde_tauri_sin_token(client):
    r = client.options("/health", headers={"Origin": "tauri://localhost",
                                           "Access-Control-Request-Method": "GET"})
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "tauri://localhost"


def test_cors_rechaza_otros_origenes(client):
    r = client.options("/health", headers={"Origin": "https://ejemplo.com",
                                           "Access-Control-Request-Method": "GET"})
    assert "access-control-allow-origin" not in r.headers
