import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cribaengine.api.app import create_app
from cribaengine.core.secret_store import MemoryStore
from cribaengine.core.settings import Settings
from tests.conftest import TOKEN

Image = pytest.importorskip("PIL.Image")
pytest.importorskip("imagehash")

AUTH = {"Authorization": f"Bearer {TOKEN}"}
BASE = "/api/v1/criba-local"


@pytest.fixture
def api_client(tmp_path):
    settings = Settings(token=TOKEN, data_dir=tmp_path / "data", cache_dir=tmp_path / "cache")
    app = create_app(settings, MemoryStore())
    if "fotos" not in app.state.modulos_activos:
        pytest.skip("El extra de fotos no está instalado")
    with TestClient(app) as client:
        yield client


def _foto(path: Path) -> None:
    path.parent.mkdir(parents=True)
    Image.new("RGB", (80, 60), (30, 80, 120)).save(path, "JPEG")


def test_analisis_local_genera_resultados_seguros_y_no_toca_origen(api_client, tmp_path):
    takeout = tmp_path / "Takeout"
    foto = takeout / "Google Fotos" / "Photos from 2024" / "IMG_0001.jpg"
    _foto(foto)
    foto.with_name(foto.name + ".supplemental-metadata.json").write_text(
        json.dumps({"photoTakenTime": {"timestamp": "1700000000"}}), encoding="utf-8")
    antes = {p.relative_to(takeout): p.read_bytes() for p in takeout.rglob("*") if p.is_file()}

    response = api_client.post(f"{BASE}/analisis", json={"rutas": [str(takeout)]}, headers=AUTH)
    assert response.status_code == 202
    trabajo = response.json()
    assert trabajo["tipo"] == "criba_local"
    assert trabajo["parametros"] == {}
    assert str(takeout) not in response.text

    terminado = api_client.app.state.jobs.wait(trabajo["id"], timeout=30)
    assert terminado.status == "DONE"
    consultado = api_client.get(f"{BASE}/{trabajo['id']}/resultados", headers=AUTH)
    assert consultado.status_code == 200
    datos = consultado.json()
    assert datos["resumen"]["ficheros"] == 1
    assert set(datos["archivos"]) == {"informe", "csv", "resumen"}
    assert str(takeout) not in consultado.text
    assert api_client.get(f"{BASE}/{trabajo['id']}/resultados").status_code == 401

    informe = api_client.get(datos["archivos"]["informe"], headers=AUTH)
    assert informe.status_code == 200 and "text/html" in informe.headers["content-type"]
    miniatura = next(
        linea.split('src="', 1)[1].split('"', 1)[0]
        for linea in informe.text.splitlines()
        if 'src="miniaturas/' in linea
    )
    imagen = api_client.get(f"{BASE}/{trabajo['id']}/archivos/{miniatura}", headers=AUTH)
    assert imagen.status_code == 200 and imagen.headers["content-type"] == "image/jpeg"
    csv = api_client.get(datos["archivos"]["csv"], headers=AUTH)
    assert csv.status_code == 200 and "attachment" in csv.headers["content-disposition"]
    resumen = api_client.get(datos["archivos"]["resumen"], headers=AUTH)
    assert resumen.status_code == 200 and resumen.json()["ficheros"] == 1
    assert api_client.get(f"{BASE}/{trabajo['id']}/archivos/criba.db", headers=AUTH).status_code == 404

    despues = {p.relative_to(takeout): p.read_bytes() for p in takeout.rglob("*") if p.is_file()}
    assert antes == despues


def test_analisis_local_valida_origen_y_exige_autenticacion(api_client, tmp_path):
    sin_token = api_client.post(f"{BASE}/analisis", json={"rutas": [str(tmp_path)]})
    assert sin_token.status_code == 401

    no_existe = api_client.post(f"{BASE}/analisis", json={"rutas": [str(tmp_path / "no-existe")]},
                                headers=AUTH)
    assert no_existe.status_code == 422 and no_existe.json()["codigo"] == "origen_no_valido"

    archivo = tmp_path / "no-es-takeout.zip"
    archivo.write_text("no es un zip", encoding="utf-8")
    no_zip = api_client.post(f"{BASE}/analisis", json={"rutas": [str(archivo)]}, headers=AUTH)
    assert no_zip.status_code == 422 and no_zip.json()["codigo"] == "origen_no_valido"

    assert api_client.post(f"{BASE}/analisis", json={"rutas": []}, headers=AUTH).status_code == 422


def test_resultados_solo_para_trabajo_criba_terminado(api_client):
    prueba = api_client.post("/api/v1/trabajos/prueba", json={"pasos": 1, "espera": 0}, headers=AUTH).json()
    api_client.app.state.jobs.wait(prueba["id"], timeout=10)
    respuesta = api_client.get(f"{BASE}/{prueba['id']}/resultados", headers=AUTH)
    assert respuesta.status_code == 404


def test_no_analiza_la_carpeta_de_resultados(tmp_path):
    app = create_app(Settings(token=TOKEN, data_dir=tmp_path / "data", cache_dir=tmp_path / "cache"),
                     MemoryStore())
    if "fotos" not in app.state.modulos_activos:
        pytest.skip("El extra de fotos no está instalado")
    resultados = tmp_path / "data" / "criba-local"
    resultados.mkdir(parents=True)
    with TestClient(app) as client:
        response = client.post(f"{BASE}/analisis", json={"rutas": [str(resultados)]}, headers=AUTH)
        assert response.status_code == 422
        assert response.json()["codigo"] == "origen_no_valido"
