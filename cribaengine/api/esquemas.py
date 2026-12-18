"""Lo que devuelve la API, con los nombres en español (SPEC-005 FR-002).

Los modelos internos (``core.models``) siguen como están; aquí se traducen al contrato público.
"""
from typing import Any, Literal

from pydantic import BaseModel

from cribaengine.core.models import Job, JobStatus

EstadoTrabajo = Literal["pendiente", "en_curso", "terminado", "fallido", "cancelado"]

ESTADOS: dict[JobStatus, str] = {
    JobStatus.PENDING: "pendiente",
    JobStatus.RUNNING: "en_curso",
    JobStatus.DONE: "terminado",
    JobStatus.FAILED: "fallido",
    JobStatus.CANCELLED: "cancelado",
}


class Trabajo(BaseModel):
    id: str
    tipo: str
    estado: EstadoTrabajo
    avance: float
    total: int | None = None
    mensaje: str | None = None
    parametros: dict[str, Any] = {}
    resultado: dict[str, Any] | None = None
    error: str | None = None
    creado_en: str
    empezado_en: str | None = None
    terminado_en: str | None = None

    @classmethod
    def de(cls, job: Job) -> "Trabajo":
        parametros = {} if job.type == "criba_local" else job.params
        error = job.error
        if job.type == "criba_local" and error:
            for ruta in job.params.get("rutas", []):
                error = error.replace(ruta, "[origen]")
        return cls(id=job.id, tipo=job.type, estado=ESTADOS[job.status], avance=job.progress,
                   total=job.total, mensaje=job.message, parametros=parametros, resultado=job.result,
                   error=error, creado_en=job.created_at, empezado_en=job.started_at,
                   terminado_en=job.finished_at)
