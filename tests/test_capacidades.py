"""T-009 · SPEC-002: capacidades, licencia de desarrollo y bloqueo de funciones Pro."""
from fastapi import APIRouter
from fastapi.testclient import TestClient

from cribaengine.api import app as app_mod
from cribaengine.core.licencia import edicion, verificar
from cribaengine.core.settings import Modulos, Settings
from tests.conftest import TOKEN

AUTH = {"Authorization": f"Bearer {TOKEN}"}


def ajustes(tmp_path, **cambios) -> Settings:
    return Settings(token=TOKEN, data_dir=tmp_path / "datos", cache_dir=tmp_path / "cache", **cambios)


def capacidades(tmp_path, secrets, monkeypatch, **cambios) -> dict:
    monkeypatch.setattr(app_mod, "librerias_instaladas", lambda _libs: True)
    with TestClient(app_mod.create_app(ajustes(tmp_path, **cambios), secrets)) as c:
        r = c.get("/api/v1/capacidades", headers=AUTH)
        assert r.status_code == 200
        return r.json()


def modulos(caps: dict) -> dict:
    return {m["nombre"]: m for m in caps["modulos"]}


def test_por_defecto_local_con_fotos_y_sin_licencia(tmp_path, secrets, monkeypatch):
    caps = capacidades(tmp_path, secrets, monkeypatch)
    assert caps["edicion"] == "local" and caps["perfil"] == "personal"
    assert caps["licencia"]["estado"] == "sin_licencia"
    assert modulos(caps)["fotos"]["activo"] is True
    assert modulos(caps)["documentos"]["activo"] is False and modulos(caps)["documentos"]["motivo"]
    assert caps["version"]


def test_pro_con_licencia_de_desarrollo(tmp_path, secrets, monkeypatch):
    caps = capacidades(tmp_path, secrets, monkeypatch, perfil="pro", licencia="desarrollo-pro",
                       modo_desarrollo=True, modulos=Modulos(fotos=True, documentos=True))
    assert caps["edicion"] == "pro"
    assert caps["licencia"]["estado"] == "valida"
    assert modulos(caps)["fotos"]["activo"] and modulos(caps)["documentos"]["activo"]


def test_perfil_pro_sin_licencia_es_local(tmp_path, secrets, monkeypatch):
    caps = capacidades(tmp_path, secrets, monkeypatch, perfil="pro", modulos=Modulos(documentos=True))
    assert caps["edicion"] == "local"
    assert modulos(caps)["documentos"]["motivo"] == "no incluido en la licencia"


def test_licencia_de_desarrollo_sin_modo_desarrollo_se_ignora(tmp_path):
    s = ajustes(tmp_path, perfil="pro", licencia="desarrollo-pro")
    lic = verificar(s)
    assert lic.estado == "no_valida" and "modo desarrollo" in lic.motivo
    assert edicion(s, lic) == "local"


def test_licencia_desconocida_no_vale(tmp_path):
    s = ajustes(tmp_path, perfil="pro", licencia="cualquier-cosa", modo_desarrollo=True)
    assert verificar(s).estado == "no_valida" and edicion(s, verificar(s)) == "local"


def test_capacidades_piden_autenticacion(client):
    r = client.get("/api/v1/capacidades")
    assert r.status_code == 401 and r.json()["codigo"] == "no_autenticado"


def test_ruta_pro_en_edicion_local_dice_disponible_en_pro(tmp_path, secrets, monkeypatch):
    ejecutada = []
    pro = APIRouter()

    @pro.post("/documentos/prueba")
    def _funcion_pro():
        ejecutada.append(True)
        return {"ok": True}

    monkeypatch.setitem(app_mod.RUTAS_POR_MODULO, "documentos", [pro])
    monkeypatch.setattr(app_mod, "librerias_instaladas", lambda _libs: True)

    local = ajustes(tmp_path, perfil="pro", modulos=Modulos(documentos=True))  # sin licencia
    with TestClient(app_mod.create_app(local, secrets)) as c:
        r = c.post("/api/v1/documentos/prueba", headers=AUTH)
        assert r.status_code == 403
        assert r.json() == {"codigo": "solo_en_pro", "mensaje": "Disponible en Pro"}
    assert ejecutada == []  # no se ejecutó nada

    con_licencia = local.model_copy(update={"licencia": "desarrollo-pro", "modo_desarrollo": True,
                                            "data_dir": tmp_path / "otra"})
    with TestClient(app_mod.create_app(con_licencia, secrets)) as c:
        assert c.post("/api/v1/documentos/prueba", headers=AUTH).json() == {"ok": True}


def test_licencia_por_entorno(tmp_path, monkeypatch):
    monkeypatch.setenv("CRIBA_MODO_DESARROLLO", "1")
    monkeypatch.setenv("CRIBA_LICENCIA", "desarrollo-pro")
    monkeypatch.setenv("CRIBA_PERFIL", "pro")
    s = Settings.cargar(tmp_path / "no-existe.yaml")
    assert edicion(s, verificar(s)) == "pro"
    assert "desarrollo-pro" not in repr(s)
