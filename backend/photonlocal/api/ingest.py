"""Rutas de ingesta (RF-04). Crean un job y devuelven enseguida; el progreso va por SSE."""
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field

from photonlocal.core.models import Job

router = APIRouter(prefix="/ingest")


class TakeoutRequest(BaseModel):
    paths: list[str] = Field(min_length=1, description="ZIP de Takeout (uno o varios) o carpetas ya descomprimidas")


@router.post("/takeout", status_code=status.HTTP_202_ACCEPTED)
def ingest_takeout(body: TakeoutRequest, request: Request) -> Job:
    missing = [p for p in body.paths if not Path(p).exists()]
    if missing:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"No existen: {', '.join(missing)}")
    return request.app.state.jobs.submit("ingest_takeout", {"paths": body.paths})
