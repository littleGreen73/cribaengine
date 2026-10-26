import sys

from photonlocal.core.logging import setup_logging
from photonlocal.core.settings import APP_NAME, Settings


def test_token_aleatorio_por_sesion():
    assert Settings().token != Settings().token
    assert len(Settings().token) >= 32


def test_token_no_aparece_en_repr():
    s = Settings(token="secreto")
    assert "secreto" not in repr(s)


def test_lee_variables_de_entorno(monkeypatch, tmp_path):
    monkeypatch.setenv("PHOTONLOCAL_TOKEN", "desde-tauri")
    monkeypatch.setenv("PHOTONLOCAL_DATA_DIR", str(tmp_path))
    s = Settings()
    assert s.token == "desde-tauri"
    assert s.data_dir == tmp_path


def test_carpeta_de_datos_por_sistema():
    path = str(Settings().data_dir)
    assert path.endswith(APP_NAME)
    if sys.platform == "darwin":
        assert "Application Support" in path


def test_logs_en_fichero(settings):
    log = setup_logging(settings)
    log.info("hola")
    for h in log.handlers:
        h.flush()
    assert "hola" in (settings.logs_dir / "backend.log").read_text(encoding="utf-8")
    for h in log.handlers:
        h.close()
