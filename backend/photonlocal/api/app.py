"""Aplicación FastAPI del backend (TEC-01 §1.5)."""
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import partial

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from photonlocal import __version__
from photonlocal.api import google, health, ingest, jobs
from photonlocal.api.auth import require_token
from photonlocal.core.db import Database
from photonlocal.core.jobs import JobManager, selftest_job
from photonlocal.core.repositories import JobRepository, MediaRepository, SettingsRepository
from photonlocal.core.secret_store import KeyringStore, SecretStore
from photonlocal.core.settings import Settings
from photonlocal.sources import drive, takeout
from photonlocal.sources.drive import DriveClient
from photonlocal.sources.google_auth import GoogleAuth

log = logging.getLogger(__name__)

# Orígenes de la ventana Tauri (macOS / Windows) y del servidor de desarrollo de Vite.
ALLOWED_ORIGINS = ["tauri://localhost", "http://tauri.localhost", "http://localhost:1420"]


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    yield
    app.state.jobs.shutdown()


def create_app(settings: Settings | None = None, secrets: SecretStore | None = None) -> FastAPI:
    settings = settings or Settings()
    app = FastAPI(title="PhotonLocal backend", version=__version__, lifespan=lifespan,
                  dependencies=[Depends(require_token)],
                  docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    app.state.db = Database(settings.db_path)
    app.state.db.migrate()
    app.state.google = GoogleAuth(secrets or KeyringStore(), SettingsRepository(app.state.db))

    job_repo = JobRepository(app.state.db)
    interrupted = job_repo.mark_interrupted()
    if interrupted:
        log.warning("%d job(s) de una ejecución anterior marcados como interrumpidos", interrupted)
    app.state.jobs = JobManager(job_repo)
    app.state.jobs.register("selftest", selftest_job)
    app.state.jobs.register("ingest_takeout", partial(takeout.ingest, media=MediaRepository(app.state.db),
                                                      staging_root=settings.cache_dir / "staging"))
    app.state.jobs.register("google_connect", partial(_google_connect, google=app.state.google))
    app.state.drive_client = lambda: DriveClient(app.state.google.session())
    app.state.jobs.register("ingest_drive", partial(drive.ingest, media=MediaRepository(app.state.db),
                                                    client_factory=lambda: app.state.drive_client()))

    app.add_middleware(CORSMiddleware, allow_origins=ALLOWED_ORIGINS,
                       allow_methods=["*"], allow_headers=["*"])
    app.include_router(health.router)
    app.include_router(jobs.router)
    app.include_router(ingest.router)
    app.include_router(google.router)
    return app


def _google_connect(ctx, params, *, google: GoogleAuth) -> dict:
    ctx.report(progress=0, message="Esperando la autorización en el navegador…")
    status = google.connect()
    return {"email": status.email, "name": status.name}
