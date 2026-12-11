"""``GET /api/v1/estado``: el motor responde (antes ``/health``)."""
import platform
import sys

from fastapi import APIRouter
from pydantic import BaseModel

from cribaengine import __version__

router = APIRouter(prefix="/estado", tags=["estado"])


class Estado(BaseModel):
    estado: str
    version: str
    plataforma: str
    python: str


@router.get("", response_model=Estado)
def estado() -> Estado:
    return Estado(estado="ok", version=__version__, plataforma=sys.platform, python=platform.python_version())
