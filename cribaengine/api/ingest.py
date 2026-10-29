"""Rutas de ingesta (RF-04). Crean un job y devuelven enseguida; el progreso va por SSE."""
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field

from cribaengine.core.models import Job

router = APIRouter(prefix="/ingest")


class TakeoutRequest(BaseModel):
    paths: list[str] = Field(min_length=1, description="ZIP de Takeout (uno o varios) o carpetas ya descomprimidas")


class DriveRequest(BaseModel):
    folder_ids: list[str] = Field(default_factory=lambda: ["root"], description='Carpetas de Drive; "root" = Mi unidad')
    recursive: bool = True


@router.post("/drive", status_code=status.HTTP_202_ACCEPTED)
def ingest_drive(body: DriveRequest, request: Request) -> Job:
    if not request.app.state.google.status().connected:
        raise HTTPException(status.HTTP_409_CONFLICT, "No hay ninguna cuenta de Google conectada")
    return request.app.state.jobs.submit("ingest_drive", body.model_dump())


@router.post("/takeout", status_code=status.HTTP_202_ACCEPTED)
def ingest_takeout(body: TakeoutRequest, request: Request) -> Job:
    missing = [p for p in body.paths if not Path(p).exists()]
    if missing:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"No existen: {', '.join(missing)}")
    return request.app.state.jobs.submit("ingest_takeout", {"paths": body.paths})
