"""Ingesta de Takeout y de Drive. Crean un trabajo y devuelven enseguida; el avance va por SSE."""
from pathlib import Path

from fastapi import APIRouter, Request, status
from pydantic import BaseModel, Field

from cribaengine.api.errores import ErrorApi
from cribaengine.api.esquemas import Trabajo

router = APIRouter(prefix="/ingesta", tags=["ingesta"])


class PeticionTakeout(BaseModel):
    rutas: list[str] = Field(min_length=1, description="ZIP de Takeout (uno o varios) o carpetas ya descomprimidas")


class PeticionDrive(BaseModel):
    carpetas: list[str] = Field(default_factory=lambda: ["root"], description='Carpetas de Drive; "root" = Mi unidad')
    recursivo: bool = True


@router.post("/drive", status_code=status.HTTP_202_ACCEPTED, response_model=Trabajo)
def ingesta_drive(peticion: PeticionDrive, request: Request) -> Trabajo:
    if not request.app.state.google.status().connected:
        raise ErrorApi(status.HTTP_409_CONFLICT, "google_no_conectado", "No hay ninguna cuenta de Google conectada")
    params = {"folder_ids": peticion.carpetas, "recursive": peticion.recursivo}
    return Trabajo.de(request.app.state.jobs.submit("ingest_drive", params))


@router.post("/takeout", status_code=status.HTTP_202_ACCEPTED, response_model=Trabajo)
def ingesta_takeout(peticion: PeticionTakeout, request: Request) -> Trabajo:
    faltan = [p for p in peticion.rutas if not Path(p).exists()]
    if faltan:
        raise ErrorApi(status.HTTP_422_UNPROCESSABLE_CONTENT, "ruta_no_existe", f"No existen: {', '.join(faltan)}")
    return Trabajo.de(request.app.state.jobs.submit("ingest_takeout", {"paths": peticion.rutas}))
