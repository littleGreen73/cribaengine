"""Tareas largas en segundo plano (ingesta, análisis, importación…) con progreso y cancelación.

Cada tipo de job se registra con una función ``handler(ctx, params) -> result``. El handler informa
del avance con ``ctx.report(...)`` y comprueba ``ctx.check_cancelled()`` en sus bucles.
El estado vivo está en memoria (para el SSE) y se guarda en SQLite con un ritmo limitado.
"""
# Anotaciones diferidas: el método ``list`` taparía el ``list`` de Python en el cuerpo de la clase.
from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any

from cribaengine.core.models import Job, JobStatus, now_iso
from cribaengine.core.repositories import JobRepository

log = logging.getLogger(__name__)

Handler = Callable[["JobContext", dict[str, Any]], dict[str, Any] | None]


class JobCancelled(Exception):
    """La lanza ``check_cancelled`` para cortar el handler cuando el usuario cancela."""


class JobContext:
    def __init__(self, manager: "JobManager", job_id: str):
        self._manager = manager
        self.job_id = job_id

    @property
    def cancelled(self) -> bool:
        return self._manager._cancel_events[self.job_id].is_set()

    def check_cancelled(self) -> None:
        if self.cancelled:
            raise JobCancelled

    def report(self, done: int | None = None, total: int | None = None,
               message: str | None = None, progress: float | None = None) -> None:
        """Avance como ``done`` de ``total`` elementos, o directamente ``progress`` entre 0 y 1."""
        if progress is None and done is not None and total:
            progress = done / total
        self._manager._update(self.job_id, progress=progress, total=total, message=message)


class JobManager:
    def __init__(self, repo: JobRepository, max_workers: int = 2, persist_interval: float = 0.5):
        self.repo = repo
        self.persist_interval = persist_interval
        self._handlers: dict[str, Handler] = {}
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="job")
        self._lock = threading.Lock()
        self._live: dict[str, Job] = {}
        self._versions: dict[str, int] = {}
        self._cancel_events: dict[str, threading.Event] = {}
        self._futures: dict[str, Future] = {}
        self._last_saved: dict[str, float] = {}

    # --- registro y lanzamiento -------------------------------------------------

    def register(self, job_type: str, handler: Handler) -> None:
        self._handlers[job_type] = handler

    def submit(self, job_type: str, params: dict[str, Any] | None = None) -> Job:
        if job_type not in self._handlers:
            raise KeyError(f"Tipo de job desconocido: {job_type}")
        job = self.repo.create(job_type, params)
        with self._lock:
            self._live[job.id] = job
            self._versions[job.id] = 0
            self._cancel_events[job.id] = threading.Event()
        self._futures[job.id] = self._executor.submit(self._run, job.id)
        return job.model_copy()

    def cancel(self, job_id: str) -> bool:
        """Pide la cancelación. Devuelve False si el job no existe en esta sesión o ya terminó."""
        with self._lock:
            job = self._live.get(job_id)
            if job is None or job.status.finished:
                return False
            self._cancel_events[job_id].set()
        future = self._futures.get(job_id)
        if future is not None and future.cancel():  # aún no había empezado
            self._finish(job_id, JobStatus.CANCELLED)
        return True

    def shutdown(self) -> None:
        for job_id in list(self._cancel_events):
            self._cancel_events[job_id].set()
        self._executor.shutdown(wait=False, cancel_futures=True)

    # --- consulta -----------------------------------------------------------------

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            job = self._live.get(job_id)
            if job is not None:
                return job.model_copy()
        return self.repo.get(job_id)

    def version(self, job_id: str) -> int:
        """Contador que sube con cada cambio; el SSE lo usa para saber si hay algo nuevo."""
        with self._lock:
            return self._versions.get(job_id, 0)

    def list(self, limit: int = 50) -> list[Job]:
        jobs = self.repo.list(limit)
        with self._lock:
            return [self._live[j.id].model_copy() if j.id in self._live else j for j in jobs]

    def wait(self, job_id: str, timeout: float | None = None) -> Job | None:
        future = self._futures.get(job_id)
        if future is not None:
            try:
                future.result(timeout=timeout)
            except Exception:  # el resultado ya está en el job
                pass
        return self.get(job_id)

    # --- ejecución ------------------------------------------------------------------

    def _run(self, job_id: str) -> None:
        with self._lock:
            job = self._live[job_id]
            handler = self._handlers[job.type]
            params = dict(job.params)
        self._update(job_id, status=JobStatus.RUNNING, started_at=now_iso(), force_save=True)
        ctx = JobContext(self, job_id)
        try:
            ctx.check_cancelled()
            result = handler(ctx, params)
        except JobCancelled:
            self._finish(job_id, JobStatus.CANCELLED)
        except Exception as exc:
            log.exception("Job %s (%s) ha fallado", job_id, job.type)
            self._finish(job_id, JobStatus.FAILED, error=f"{type(exc).__name__}: {exc}")
        else:
            self._finish(job_id, JobStatus.DONE, result=result or {})

    def _finish(self, job_id: str, status: JobStatus, **fields: Any) -> None:
        if status is JobStatus.DONE:
            fields["progress"] = 1.0
        self._update(job_id, status=status, finished_at=now_iso(), force_save=True, **fields)

    def _update(self, job_id: str, force_save: bool = False, **fields: Any) -> None:
        with self._lock:
            job = self._live[job_id]
            if job.status.finished:
                return
            for key, value in fields.items():
                if value is not None:
                    setattr(job, key, min(max(value, 0.0), 1.0) if key == "progress" else value)
            self._versions[job_id] += 1
            snapshot = job.model_copy()
            now = time.monotonic()
            due = force_save or now - self._last_saved.get(job_id, 0) >= self.persist_interval
            if due:
                self._last_saved[job_id] = now
        if due:
            self.repo.save(snapshot)


def selftest_job(ctx: JobContext, params: dict[str, Any]) -> dict[str, Any]:
    """Job de prueba: avanza ``steps`` pasos esperando ``delay`` segundos en cada uno.

    Sirve para probar de punta a punta el progreso y la cancelación desde la interfaz (T-123).
    """
    steps = max(1, min(int(params.get("steps", 10)), 100))
    delay = max(0.0, min(float(params.get("delay", 0.1)), 1.0))
    for i in range(steps):
        ctx.check_cancelled()
        time.sleep(delay)
        ctx.report(done=i + 1, total=steps, message=f"Paso {i + 1} de {steps}")
    return {"steps": steps}
