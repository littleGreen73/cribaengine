"""Rutas de la cuenta de Google (RF-01) y de Drive (RF-02, RF-03).

``/google/connect`` lanza un job porque espera al navegador. Sin cuenta conectada, las rutas de
Drive responden 409 con el motivo (también cuando la sesión caducó y hay que volver a conectar).
"""
from dataclasses import asdict
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel

from photonlocal.core.models import Job
from photonlocal.sources.drive import DriveClient, DriveError
from photonlocal.sources.google_auth import GoogleAuth, NotConnected

router = APIRouter(prefix="/google")


class ClientSecretRequest(BaseModel):
    path: str


def _auth(request: Request) -> GoogleAuth:
    return request.app.state.google


def _drive(request: Request) -> DriveClient:
    try:
        return request.app.state.drive_client()
    except NotConnected as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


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


@router.get("/quota")
def quota(request: Request) -> dict:
    try:
        return asdict(_drive(request).quota())
    except DriveError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc


@router.get("/folders")
def folders(request: Request, parent: str = "root") -> list[dict]:
    try:
        return [asdict(f) for f in _drive(request).folders(parent)]
    except DriveError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
