"""El motor sirve la PWA en la raíz, en el mismo puerto que la API (SPEC-003 FR-001, ADR-C02).

La carpeta es ``pwa_dir`` de la configuración (``CRIBA_PWA_DIR``); por defecto, en desarrollo,
la carpeta hermana ``../criba/pwa``. Los ficheros se sirven tal cual, sin compilar (FR-006), y
sin autenticación: la carcasa tiene que abrir para poder decir que falta la sesión. La API sí la
pide. ``sw.js`` se sirve con la versión del motor dentro, para que la PWA se actualice sola.
"""
import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles

from cribaengine import __version__

log = logging.getLogger(__name__)


def carpeta_por_defecto() -> Path:
    """``…/PROYECTOS/criba/criba/pwa`` si el motor está en ``…/PROYECTOS/criba/cribaengine``."""
    return Path(__file__).resolve().parents[3] / "criba" / "pwa"


def montar(app: FastAPI, carpeta: Path | None) -> bool:
    carpeta = Path(carpeta) if carpeta else carpeta_por_defecto()
    if not (carpeta / "index.html").is_file():
        log.warning("No se encuentra la PWA en %s: la API funciona, pero no hay app que abrir. "
                    "Indica su carpeta con CRIBA_PWA_DIR.", carpeta)
        return False

    @app.get("/sw.js", include_in_schema=False)
    def service_worker() -> Response:
        texto = (carpeta / "sw.js").read_text(encoding="utf-8").replace("__VERSION__", __version__)
        return Response(texto, media_type="text/javascript",
                        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})

    app.mount("/", StaticFiles(directory=carpeta, html=True), name="pwa")
    app.state.pwa_dir = carpeta
    return True
