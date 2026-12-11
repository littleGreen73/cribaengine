"""Cuenta de Google y Google Drive (``/api/v1/fuentes/google``).

``/conectar`` lanza un trabajo porque espera al navegador. Sin cuenta conectada, las rutas de
Drive responden 409 con el motivo (también cuando la sesión caducó y hay que volver a conectar).
Todo es de solo lectura sobre Drive.
"""
from pathlib import Path

from fastapi import APIRouter, Request, status
from pydantic import BaseModel

from cribaengine.api.errores import ErrorApi
from cribaengine.api.esquemas import Trabajo
from cribaengine.sources.drive import DriveClient, DriveError
from cribaengine.sources.google_auth import GoogleAuth, GoogleStatus, NotConnected

router = APIRouter(prefix="/fuentes/google", tags=["fuentes"])


class EstadoGoogle(BaseModel):
    cliente_configurado: bool
    conectado: bool
    correo: str | None = None
    nombre: str | None = None

    @classmethod
    def de(cls, s: GoogleStatus) -> "EstadoGoogle":
        return cls(cliente_configurado=s.client_configured, conectado=s.connected, correo=s.email, nombre=s.name)


class ClienteImportado(EstadoGoogle):
    cliente_id: str


class PeticionCliente(BaseModel):
    ruta: str


class Cuota(BaseModel):
    usado: int
    usado_en_drive: int
    usado_en_papelera: int
    limite: int | None


class Carpeta(BaseModel):
    id: str
    nombre: str


def _auth(request: Request) -> GoogleAuth:
    return request.app.state.google


def _drive(request: Request) -> DriveClient:
    try:
        return request.app.state.drive_client()
    except NotConnected as exc:
        raise ErrorApi(status.HTTP_409_CONFLICT, "google_no_conectado", str(exc)) from exc


def _error_drive(exc: DriveError) -> ErrorApi:
    return ErrorApi(status.HTTP_502_BAD_GATEWAY, "error_de_drive", str(exc))


@router.get("/estado", response_model=EstadoGoogle)
def estado(request: Request) -> EstadoGoogle:
    return EstadoGoogle.de(_auth(request).status())


@router.post("/cliente", response_model=ClienteImportado)
def importar_cliente(peticion: PeticionCliente, request: Request) -> ClienteImportado:
    try:
        cliente_id = _auth(request).import_client_secret(Path(peticion.ruta))
    except ValueError as exc:
        raise ErrorApi(status.HTTP_422_UNPROCESSABLE_CONTENT, "cliente_oauth_no_valido", str(exc)) from exc
    return ClienteImportado(cliente_id=cliente_id, **EstadoGoogle.de(_auth(request).status()).model_dump())


@router.post("/conectar", status_code=status.HTTP_202_ACCEPTED, response_model=Trabajo)
def conectar(request: Request) -> Trabajo:
    if not _auth(request).status().client_configured:
        raise ErrorApi(status.HTTP_409_CONFLICT, "falta_cliente_oauth", "Falta importar el cliente OAuth de Google")
    return Trabajo.de(request.app.state.jobs.submit("google_connect"))


@router.post("/desconectar", response_model=EstadoGoogle)
def desconectar(request: Request) -> EstadoGoogle:
    return EstadoGoogle.de(_auth(request).disconnect())


@router.get("/cuota", response_model=Cuota)
def cuota(request: Request) -> Cuota:
    try:
        q = _drive(request).quota()
    except DriveError as exc:
        raise _error_drive(exc) from exc
    return Cuota(usado=q.usage, usado_en_drive=q.usage_in_drive, usado_en_papelera=q.usage_in_trash, limite=q.limit)


@router.get("/carpetas", response_model=list[Carpeta])
def carpetas(request: Request, padre: str = "root") -> list[Carpeta]:
    try:
        return [Carpeta(id=f.id, nombre=f.name) for f in _drive(request).folders(padre)]
    except DriveError as exc:
        raise _error_drive(exc) from exc
