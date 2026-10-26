"""Rutas de la cuenta de Google (RF-01). ``/google/connect`` lanza un job porque espera al navegador."""
from dataclasses import asdict
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel

from photonlocal.core.models import Job
from photonlocal.sources.google_auth import GoogleAuth

router = APIRouter(prefix="/google")


class ClientSecretRequest(BaseModel):
    path: str


def _auth(request: Request) -> GoogleAuth:
    return request.app.state.google


@router.get("/status")
def google_status(request: Request) -> dict:
    return asdict(_auth(request).status())


@router.post("/client")
def import_client(body: ClientSecretRequest, request: Request) -> dict:
    try:
        client_id = _auth(request).import_client_secret(Path(body.path))
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return {"client_id": client_id, **asdict(_auth(request).status())}


@router.post("/connect", status_code=status.HTTP_202_ACCEPTED)
def connect(request: Request) -> Job:
    if not _auth(request).status().client_configured:
        raise HTTPException(status.HTTP_409_CONFLICT, "Falta importar el cliente OAuth de Google")
    return request.app.state.jobs.submit("google_connect")


@router.post("/disconnect")
def disconnect(request: Request) -> dict:
    return asdict(_auth(request).disconnect())
