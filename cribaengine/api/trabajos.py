"""Trabajos en segundo plano y su avance en directo por SSE (SPEC-005 FR-003, FR-005)."""
import asyncio
import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, Query, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from cribaengine.api.errores import ErrorApi, no_encontrado
from cribaengine.api.esquemas import ESTADOS, Trabajo
from cribaengine.core.jobs import JobManager
from cribaengine.core.models import Job

router = APIRouter(prefix="/trabajos", tags=["trabajos"])

POLL_SECONDS = 0.1
HEARTBEAT_SECONDS = 15.0


class ParametrosPrueba(BaseModel):
    pasos: int = Field(10, ge=1, le=100)
    espera: float = Field(0.1, ge=0, le=1)


class Cancelacion(BaseModel):
    cancelacion_pedida: bool


def _manager(request: Request) -> JobManager:
    return request.app.state.jobs


def _buscar(manager: JobManager, trabajo_id: str) -> Job:
    job = manager.get(trabajo_id)
    if job is None:
        raise no_encontrado("trabajo")
    return job


@router.get("", response_model=list[Trabajo])
def listar(request: Request, limite: int = Query(50, ge=1, le=500)) -> list[Trabajo]:
    return [Trabajo.de(j) for j in _manager(request).list(limite)]


@router.post("/prueba", status_code=status.HTTP_202_ACCEPTED, response_model=Trabajo)
def lanzar_prueba(request: Request, parametros: ParametrosPrueba | None = None) -> Trabajo:
    p = parametros or ParametrosPrueba()
    return Trabajo.de(_manager(request).submit("selftest", {"steps": p.pasos, "delay": p.espera}))


@router.get("/{trabajo_id}", response_model=Trabajo)
def consultar(trabajo_id: str, request: Request) -> Trabajo:
    return Trabajo.de(_buscar(_manager(request), trabajo_id))


@router.post("/{trabajo_id}/cancelar", status_code=status.HTTP_202_ACCEPTED, response_model=Cancelacion)
def cancelar(trabajo_id: str, request: Request) -> Cancelacion:
    manager = _manager(request)
    job = _buscar(manager, trabajo_id)
    if job.status.finished:
        raise ErrorApi(status.HTTP_409_CONFLICT, "trabajo_terminado",
                       f"El trabajo ya ha terminado ({ESTADOS[job.status]})")
    return Cancelacion(cancelacion_pedida=manager.cancel(trabajo_id))


def _sse(evento: str, job: Job) -> str:
    return f"event: {evento}\ndata: {json.dumps(Trabajo.de(job).model_dump(mode='json'))}\n\n"


@router.get("/{trabajo_id}/eventos")
async def eventos(trabajo_id: str, request: Request) -> StreamingResponse:
    """Emite ``trabajo.avance`` en cada cambio y ``trabajo.terminado`` al acabar; luego cierra.

    ``EventSource`` no permite cabeceras: el token va en ``?token=``.
    """
    manager = _manager(request)
    _buscar(manager, trabajo_id)

    async def flujo() -> AsyncIterator[str]:
        ultima_version = -1
        ultimo_envio = asyncio.get_running_loop().time()
        while True:
            if await request.is_disconnected():
                return
            version = manager.version(trabajo_id)
            job = manager.get(trabajo_id)
            if version != ultima_version:
                ultima_version = version
                ultimo_envio = asyncio.get_running_loop().time()
                yield _sse("trabajo.avance", job)
            if job.status.finished:
                yield _sse("trabajo.terminado", job)
                return
            if asyncio.get_running_loop().time() - ultimo_envio >= HEARTBEAT_SECONDS:
                ultimo_envio = asyncio.get_running_loop().time()
                yield ": ping\n\n"
            await asyncio.sleep(POLL_SECONDS)

    return StreamingResponse(flujo(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
