"""``GET /api/v1/capacidades``: qué edición es, qué módulos tiene y qué licencia (SPEC-002).

La PWA lo pide al abrirse y se adapta. Responde sin Internet y sin datos (FR-004, FR-005).
"""
from fastapi import APIRouter, Request, status
from pydantic import BaseModel

from cribaengine import __version__
from cribaengine.api.errores import ErrorApi

router = APIRouter(prefix="/capacidades", tags=["capacidades"])


class Modulo(BaseModel):
    nombre: str
    pedido: bool
    instalado: bool
    activo: bool
    motivo: str | None = None


class LicenciaOut(BaseModel):
    estado: str
    edicion: str | None = None
    titular: str | None = None
    caduca_en: str | None = None
    motivo: str | None = None


class Capacidades(BaseModel):
    edicion: str
    perfil: str
    version: str
    modulos: list[Modulo]
    licencia: LicenciaOut


@router.get("", response_model=Capacidades)
def capacidades(request: Request) -> Capacidades:
    st = request.app.state
    return Capacidades(edicion=st.edicion, perfil=st.settings.perfil, version=__version__,
                       modulos=[Modulo(**m.como_dict()) for m in st.modulos],
                       licencia=LicenciaOut(**st.licencia.como_dict()))


def requiere_pro(request: Request) -> None:
    """Dependencia de toda ruta Pro: en edición ``local`` responde «Disponible en Pro» (FR-003)."""
    if request.app.state.edicion != "pro":
        raise ErrorApi(status.HTTP_403_FORBIDDEN, "solo_en_pro", "Disponible en Pro")
