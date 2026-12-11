"""T-014 · SPEC-004: comando ``criba``."""
import json
import shutil
import subprocess
import sys
import time

import pytest

from cribaengine import cli
from cribaengine.core.secret_store import MemoryStore
from tests.test_takeout import make_takeout


@pytest.fixture(autouse=True)
def datos(tmp_path, monkeypatch):
    monkeypatch.setenv("CRIBA_DATA_DIR", str(tmp_path / "datos"))
    monkeypatch.setenv("CRIBA_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.delenv("CRIBA_CONFIG", raising=False)
    return tmp_path


def correr(*argv) -> int:
    return cli.main(list(argv), secrets=MemoryStore())


def test_estado_de_un_motor_nuevo(capsys, datos):
    assert correr("estado") == 0
    out = capsys.readouterr().out
    for trozo in ("edición local", "fotos", str(datos / "datos"), "Google: sin conectar",
                  "Catálogo: 0 elementos", "Trabajos en curso: 0"):
        assert trozo in out, trozo


def test_estado_en_json(capsys):
    assert correr("estado", "--json") == 0
    e = json.loads(capsys.readouterr().out)
    assert e["edicion"] == "local" and e["elementos"]["total"] == 0
    assert e["google"]["conectado"] is False and e["trabajos_en_curso"] == []
    assert {m["nombre"] for m in e["modulos"]} == {"fotos", "documentos", "consolidacion"}


def test_estado_rapido():
    """Hecho cuando: en un motor nuevo responde en menos de 2 s."""
    correr("estado")  # la primera crea la base de datos
    inicio = time.perf_counter()
    assert correr("estado") == 0
    assert time.perf_counter() - inicio < 2


def test_indexar_un_takeout(tmp_path, capsys):
    z = make_takeout(tmp_path / "takeout-001.zip")
    assert correr("indexar", str(z)) == 0
    out = capsys.readouterr().out
    assert "Terminado" in out and "items: 3" in out
    assert correr("estado", "--json") == 0
    assert json.loads(capsys.readouterr().out)["elementos"]["takeout"] == 3


def test_indexar_ruta_que_no_existe(tmp_path, capsys):
    assert correr("indexar", str(tmp_path / "no.zip")) == 1
    assert "no existe" in capsys.readouterr().err


def test_indexar_drive_sin_cuenta(capsys):
    assert correr("indexar", "drive") == 1
    assert "criba google connect" in capsys.readouterr().err


def test_buscar_reservado(capsys):
    assert correr("buscar", "playa", "al", "atardecer") == 0
    assert "versión posterior" in capsys.readouterr().out


def test_abrir_sin_motor_arrancado(capsys):
    assert correr("abrir") == 1
    assert "criba serve" in capsys.readouterr().err


def test_google_status_sigue_disponible(capsys):
    assert correr("google", "status") == 0
    assert "Conectado: no" in capsys.readouterr().out


def test_config_rota_sale_con_codigo_2(datos, capsys, monkeypatch):
    ruta = datos / "config.yaml"
    ruta.write_text("perfil: [\n", encoding="utf-8")
    monkeypatch.setenv("CRIBA_CONFIG", str(ruta))
    assert correr("estado") == 2
    assert "línea" in capsys.readouterr().err


@pytest.mark.skipif(shutil.which("criba") is None, reason="el comando criba no está instalado en el entorno")
def test_comando_instalado():
    r = subprocess.run(["criba", "--version"], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0 and r.stdout.startswith("criba ")


def test_python_m_cribaengine():
    r = subprocess.run([sys.executable, "-m", "cribaengine", "buscar", "x"], capture_output=True,
                       text=True, timeout=60)
    assert r.returncode == 0 and "versión posterior" in r.stdout
