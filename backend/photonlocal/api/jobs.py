"""Rutas de jobs y progreso en tiempo real por SSE (RF-05)."""
import asyncio
import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from photonlocal.core.jobs import JobManager
from photonlocal.core.models import Job

router = APIRouter(prefix="/jobs")

POLL_SECONDS = 0.1
HEARTBEAT_SECONDS = 15.0


class SelftestParams(BaseModel):
    steps: int = Field(10, ge=1, le=100)
    delay: float = Field(0.1, ge=0, le=1)


def _manager(request: Request) -> JobManager:
    return request.app.state.jobs


def _get_or_404(manager: JobManager, job_id: str) -> Job:
    job = manager.get(job_id)
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job no encontrado")
    return job


@router.get("")
def list_jobs(request: Request, limit: int = 50) -> list[Job]:
    return _manager(request).list(limit)


@router.get("/{job_id}")
def get_job(job_id: str, request: Request) -> Job:
    return _get_or_404(_manager(request), job_id)


@router.post("/selftest", status_code=status.HTTP_202_ACCEPTED)
def start_selftest(request: Request, params: SelftestParams | None = None) -> Job:
    return _manager(request).submit("selftest", (params or SelftestParams()).model_dump())


@router.post("/{job_id}/cancel", status_code=status.HTTP_202_ACCEPTED)
def cancel_job(job_id: str, request: Request) -> dict:
    manager = _manager(request)
    job = _get_or_404(manager, job_id)
    if job.status.finished:
        raise HTTPException(status.HTTP_409_CONFLICT, f"El job ya ha terminado ({job.status})")
    return {"cancel_requested": manager.cancel(job_id)}


def _sse(event: str, job: Job) -> str:
    return f"event: {event}\ndata: {json.dumps(job.model_dump(mode='json'))}\n\n"


@router.get("/{job_id}/events")
async def job_events(job_id: str, request: Request) -> StreamingResponse:
    """Emite ``progress`` en cada cambio y ``end`` al terminar; luego cierra el flujo.

    ``EventSource`` no permite cabeceras: el token va en ``?token=``.
    """
    manager = _manager(request)
    _get_or_404(manager, job_id)

    async def stream() -> AsyncIterator[str]:
        last_version = -1
        last_sent = asyncio.get_running_loop().time()
        while True:
            if await request.is_disconnected():
                return
            version = manager.version(job_id)
            job = manager.get(job_id)
            if version != last_version:
                last_version = version
                last_sent = asyncio.get_running_loop().time()
                yield _sse("progress", job)
            if job.status.finished:
                yield _sse("end", job)
                return
            if asyncio.get_running_loop().time() - last_sent >= HEARTBEAT_SECONDS:
                last_sent = asyncio.get_running_loop().time()
                yield ": ping\n\n"
            await asyncio.sleep(POLL_SECONDS)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
