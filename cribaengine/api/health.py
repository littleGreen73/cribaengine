import platform
import sys

from fastapi import APIRouter

from cribaengine import __version__

router = APIRouter()


@router.get("/health")
def health() -> dict:
    # Ollama (T-301) y los permisos de Fotos (T-212) se añadirán aquí.
    return {
        "status": "ok",
        "version": __version__,
        "platform": sys.platform,
        "python": platform.python_version(),
    }
