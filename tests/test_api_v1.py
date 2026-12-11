"""T-008 · SPEC-005: toda la API bajo /api/v1, en español y con errores {codigo, mensaje}."""
import re

import pytest

from cribaengine import __version__
from tests.conftest import TOKEN

AUTH = {"Authorization": f"Bearer {TOKEN}"}


def test_estado_con_token(client):
    r = client.get("/api/v1/estado", headers=AUTH)
    assert r.status_code == 200
    assert r.json()["estado"] == "ok" and r.json()["version"] == __version__


def test_sin_token_401_en_espanol(client):
    r = client.get("/api/v1/estado")
    assert r.status_code == 401
    assert r.headers["www-authenticate"] == "Bearer"
    assert r.json() == {"codigo": "no_autenticado", "mensaje": "Falta el token o no es válido"}


def test_token_incorrecto_401(client):
    assert client.get("/api/v1/estado", headers={"Authorization": "Bearer otro"}).status_code == 401


def test_token_en_query_para_sse(client):
    assert client.get(f"/api/v1/estado?token={TOKEN}").status_code == 200


@pytest.mark.parametrize("ruta", ["/health", "/jobs", "/ingest/takeout", "/google/status", "/api/v2/estado",
                                  "/docs", "/openapi.json"])
def test_rutas_antiguas_y_versiones_inexistentes_no_existen(client, ruta):
    r = client.get(ruta, headers=AUTH)
    assert r.status_code == 404
    assert r.json()["codigo"] == "ruta_no_encontrada"


def test_descripcion_de_la_api_con_autenticacion(client):
    assert client.get("/api/v1/openapi.json").status_code == 401
    r = client.get("/api/v1/openapi.json", headers=AUTH)
    assert r.status_code == 200
    rutas = list(r.json()["paths"])
    assert rutas and all(p.startswith("/api/v1/") for p in rutas)


def test_todas_las_rutas_en_v1_y_en_espanol(client):
    """SC-001: un test recorre la API."""
    rutas = client.get("/api/v1/openapi.json", headers=AUTH).json()["paths"]
    ingles = re.compile(r"/(jobs?|health|ingest|status|cancel|events|folders|quota|connect|disconnect|client)\b")
    for ruta in rutas:
        assert ruta.startswith("/api/v1/"), ruta
        assert not ingles.search(ruta), ruta
    for esperada in ("/api/v1/estado", "/api/v1/trabajos", "/api/v1/trabajos/{trabajo_id}/eventos",
                     "/api/v1/ingesta/takeout", "/api/v1/ingesta/drive", "/api/v1/fuentes/google/estado"):
        assert esperada in rutas


def test_dato_que_falta_dice_cual_en_espanol(client):
    r = client.post("/api/v1/ingesta/takeout", json={}, headers=AUTH)
    assert r.status_code == 422
    assert r.json()["codigo"] == "datos_no_validos"
    assert "rutas (falta)" in r.json()["mensaje"]


def test_metodo_no_permitido_en_espanol(client):
    r = client.delete("/api/v1/estado", headers=AUTH)
    assert r.status_code == 405 and r.json()["codigo"] == "metodo_no_permitido"


def test_primera_vez_listas_vacias(client):
    assert client.get("/api/v1/trabajos", headers=AUTH).json() == []


def test_ninguna_ruta_borra(client):
    """FR-007: la API no tiene rutas DELETE."""
    rutas = client.get("/api/v1/openapi.json", headers=AUTH).json()["paths"]
    assert not any("delete" in metodos for metodos in rutas.values())


def test_cors_preflight_sin_token(client):
    r = client.options("/api/v1/estado", headers={"Origin": "tauri://localhost",
                                                  "Access-Control-Request-Method": "GET"})
    assert r.status_code == 200


def test_cors_rechaza_otros_origenes(client):
    r = client.options("/api/v1/estado", headers={"Origin": "https://ejemplo.com",
                                                  "Access-Control-Request-Method": "GET"})
    assert "access-control-allow-origin" not in r.headers
