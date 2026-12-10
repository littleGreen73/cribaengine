"""T-003 · SPEC-001 FR-003…FR-005: módulos activos = pedidos y con su extra instalado."""
from fastapi import APIRouter
from fastapi.testclient import TestClient

from cribaengine.api import app as app_mod
from cribaengine.core.modulos import (
    NO_PEDIDO,
    activos,
    estado_modulos,
    librerias_instaladas,
)
from cribaengine.core.settings import Modulos, Settings
from tests.conftest import TOKEN


def todo_instalado(_libs):
    return True


def nada_instalado(_libs):
    return False


def por_nombre(estados):
    return {e.nombre: e for e in estados}


def test_por_defecto_solo_fotos(settings):
    estados = por_nombre(estado_modulos(settings, todo_instalado))
    assert activos(estados.values()) == {"fotos"}
    assert estados["documentos"].motivo == NO_PEDIDO


def test_pedido_sin_extra_figura_no_instalado(settings):
    s = settings.model_copy(update={"modulos": Modulos(fotos=True, documentos=True)})
    estados = por_nombre(estado_modulos(s, lambda libs: "pypdfium2" not in libs, edicion="pro"))
    assert estados["fotos"].activo
    doc = estados["documentos"]
    assert doc.pedido and not doc.instalado and not doc.activo
    assert doc.motivo == "no instalado: falta instalar cribaengine[documentos]"


def test_consolidacion_usa_el_extra_documentos(settings):
    s = settings.model_copy(update={"modulos": Modulos(consolidacion=True)})
    cons = por_nombre(estado_modulos(s, nada_instalado, edicion="pro"))["consolidacion"]
    assert "cribaengine[documentos]" in cons.motivo


def test_comprobacion_real_de_librerias():
    assert librerias_instaladas(["json", "pathlib"])
    assert not librerias_instaladas(["json", "libreria_que_no_existe_xyz"])


def test_modulo_inactivo_no_expone_rutas(tmp_path, monkeypatch, secrets):
    prueba = APIRouter()

    @prueba.get("/prueba-documentos")
    def _ruta():
        return {"ok": True}

    monkeypatch.setitem(app_mod.RUTAS_POR_MODULO, "documentos", [prueba])
    monkeypatch.setattr(app_mod, "librerias_instaladas", todo_instalado)
    cabecera = {"Authorization": f"Bearer {TOKEN}"}

    sin = Settings(token=TOKEN, data_dir=tmp_path / "a", cache_dir=tmp_path / "c")
    with TestClient(app_mod.create_app(sin, secrets)) as c:
        assert c.get("/api/v1/prueba-documentos", headers=cabecera).status_code == 404
        assert "documentos" not in c.app.state.modulos_activos

    con = sin.model_copy(update={"modulos": Modulos(documentos=True), "data_dir": tmp_path / "b",
                                 "perfil": "pro", "licencia": "desarrollo-pro", "modo_desarrollo": True})
    with TestClient(app_mod.create_app(con, secrets)) as c:
        assert c.get("/api/v1/prueba-documentos", headers=cabecera).json() == {"ok": True}
