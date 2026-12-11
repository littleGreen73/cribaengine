"""T-011 · SPEC-003: el motor sirve la PWA en la raíz, sin compilar, y la API sigue protegida."""
import json

import pytest
from fastapi.testclient import TestClient

from cribaengine import __version__
from cribaengine.api.app import create_app
from cribaengine.api.pwa import carpeta_por_defecto
from cribaengine.core.settings import Settings
from tests.conftest import TOKEN


@pytest.fixture
def pwa(tmp_path):
    carpeta = tmp_path / "pwa"
    carpeta.mkdir()
    (carpeta / "index.html").write_text('<!doctype html><html lang="es"><title>Criba</title></html>', encoding="utf-8")
    (carpeta / "sw.js").write_text('const CACHE = "criba-carcasa-__VERSION__";', encoding="utf-8")
    (carpeta / "manifest.webmanifest").write_text(json.dumps({"name": "Criba"}), encoding="utf-8")
    return carpeta


@pytest.fixture
def con_pwa(tmp_path, pwa, secrets):
    s = Settings(token=TOKEN, data_dir=tmp_path / "datos", cache_dir=tmp_path / "cache", pwa_dir=pwa)
    with TestClient(create_app(s, secrets)) as c:
        yield c


def test_la_raiz_sirve_la_pwa_sin_autenticacion(con_pwa):
    r = con_pwa.get("/")
    assert r.status_code == 200 and "Criba" in r.text


def test_manifest(con_pwa):
    assert con_pwa.get("/manifest.webmanifest").json()["name"] == "Criba"


def test_sw_con_la_version_del_motor(con_pwa):
    r = con_pwa.get("/sw.js")
    assert r.status_code == 200 and f"criba-carcasa-{__version__}" in r.text
    assert "javascript" in r.headers["content-type"] and r.headers["cache-control"] == "no-cache"


def test_la_api_sigue_pidiendo_autenticacion(con_pwa):
    assert con_pwa.get("/api/v1/capacidades").status_code == 401


def test_ruta_de_api_que_no_existe_sigue_en_espanol(con_pwa):
    r = con_pwa.get("/api/v1/no-existe", headers={"Authorization": f"Bearer {TOKEN}"})
    assert r.status_code == 404 and r.json()["codigo"] == "ruta_no_encontrada"


def test_sin_carpeta_de_pwa_la_api_funciona(tmp_path, secrets):
    s = Settings(token=TOKEN, data_dir=tmp_path / "d", cache_dir=tmp_path / "c", pwa_dir=tmp_path / "no")
    with TestClient(create_app(s, secrets)) as c:
        assert c.get("/api/v1/estado", headers={"Authorization": f"Bearer {TOKEN}"}).status_code == 200
        assert c.get("/").status_code == 404


def test_carpeta_por_defecto_es_la_hermana():
    assert carpeta_por_defecto().parts[-2:] == ("criba", "pwa")


@pytest.mark.skipif(not (carpeta_por_defecto() / "index.html").is_file(), reason="sin el repo criba al lado")
def test_la_pwa_real_es_coherente():
    carpeta = carpeta_por_defecto()
    m = json.loads((carpeta / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert m["lang"] == "es" and m["display"] == "standalone"
    for icono in m["icons"]:
        assert (carpeta / icono["src"]).is_file()
    sw = (carpeta / "sw.js").read_text(encoding="utf-8")
    assert "__VERSION__" in sw and "/api/" in sw
    for f in carpeta.glob("*"):
        if f.suffix in (".html", ".css", ".js"):
            texto = f.read_text(encoding="utf-8")
            assert "googleapis" not in texto and "fonts.gstatic" not in texto, f.name
