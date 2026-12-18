"""Aplicación FastAPI del motor. Toda la API va bajo ``/api/v1`` y en español (SPEC-005, ADR-C05)."""
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import partial

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from cribaengine import __version__
from cribaengine.api import acceso, capacidades, criba_local, errores, estado, fuentes_google, ingesta, pwa, trabajos
from cribaengine.api.auth import require_token
from cribaengine.core.acceso import Enlaces, Sesiones
from cribaengine.core.db import Database
from cribaengine.core.jobs import JobManager, selftest_job
from cribaengine.core.licencia import edicion, verificar
from cribaengine.core.modulos import MODULOS, NO_LICENCIA, activos, estado_modulos, librerias_instaladas
from cribaengine.core.repositories import (
    JobRepository,
    MediaRepository,
    SettingsRepository,
)
from cribaengine.core.secret_store import KeyringStore, SecretStore
from cribaengine.core.settings import Settings
from cribaengine.sources import drive, takeout
from cribaengine.sources.drive import DriveClient
from cribaengine.sources.google_auth import GoogleAuth

log = logging.getLogger(__name__)

# Orígenes de la ventana Tauri (macOS / Windows) y del servidor de desarrollo de Vite.
ALLOWED_ORIGINS = ["tauri://localhost", "http://tauri.localhost", "http://localhost:1420"]

# Rutas de cada módulo. Solo se registran si el módulo está activo (SPEC-001 FR-005).
# Los módulos aún no tienen rutas propias: llegan en las fases 1 a 3.
PREFIJO = "/api/v1"

RUTAS_POR_MODULO: dict[str, list[APIRouter]] = {
    "fotos": [criba_local.router], "documentos": [], "consolidacion": [],
}


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    yield
    app.state.jobs.shutdown()


def create_app(settings: Settings | None = None, secrets: SecretStore | None = None) -> FastAPI:
    settings = settings or Settings()
    app = FastAPI(title="CribaEngine", version=__version__, lifespan=lifespan,
                  description="API local de CribaEngine. Errores: {codigo, mensaje}.",
                  docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    app.state.licencia = verificar(settings)
    app.state.edicion = edicion(settings, app.state.licencia)
    app.state.modulos = estado_modulos(settings, librerias_instaladas, app.state.edicion)
    app.state.modulos_activos = activos(app.state.modulos)
    for modulo in app.state.modulos:
        if modulo.pedido and not modulo.activo:
            log.warning("Módulo %s no disponible: %s", modulo.nombre, modulo.motivo)
    app.state.db = Database(settings.db_path)
    app.state.db.migrate()
    app.state.enlaces = Enlaces()
    app.state.sesiones = Sesiones(app.state.db)
    app.state.google = GoogleAuth(secrets or KeyringStore(), SettingsRepository(app.state.db))

    job_repo = JobRepository(app.state.db)
    interrupted = job_repo.mark_interrupted()
    if interrupted:
        log.warning("%d job(s) de una ejecución anterior marcados como interrumpidos", interrupted)
    app.state.jobs = JobManager(job_repo)
    app.state.jobs.register("selftest", selftest_job)
    app.state.jobs.register("ingest_takeout", partial(takeout.ingest, media=MediaRepository(app.state.db),
                                                      staging_root=settings.cache_dir / "staging"))
    app.state.jobs.register("criba_local", partial(criba_local.ejecutar_analisis, data_dir=settings.data_dir))
    app.state.jobs.register("google_connect", partial(_google_connect, google=app.state.google))
    app.state.drive_client = lambda: DriveClient(app.state.google.session())
    app.state.jobs.register("ingest_drive", partial(drive.ingest, media=MediaRepository(app.state.db),
                                                    client_factory=lambda: app.state.drive_client()))

    app.add_middleware(CORSMiddleware, allow_origins=ALLOWED_ORIGINS,
                       allow_methods=["*"], allow_headers=["*"])
    errores.registrar(app)
    # Toda la API pide autenticación; solo el canje del enlace de un solo uso queda fuera.
    protegida = [Depends(require_token)]
    app.include_router(acceso.publico)
    for router in (estado.router, capacidades.router, acceso.api, trabajos.router, ingesta.router,
                   fuentes_google.router):
        app.include_router(router, prefix=PREFIJO, dependencies=protegida)
    for modulo in app.state.modulos:
        # Activo: sus rutas. Pedido e instalado pero sin licencia Pro: sus rutas responden
        # «Disponible en Pro» (SPEC-002 FR-003). Cualquier otro caso: sin rutas (SPEC-001 FR-005).
        bloqueado = modulo.motivo == NO_LICENCIA and modulo.instalado
        if not (modulo.activo or bloqueado):
            continue
        guardas = protegida + ([Depends(capacidades.requiere_pro)] if MODULOS[modulo.nombre].solo_pro else [])
        for router in RUTAS_POR_MODULO.get(modulo.nombre, []):
            app.include_router(router, prefix=PREFIJO, dependencies=guardas)

    @app.get(f"{PREFIJO}/openapi.json", include_in_schema=False, dependencies=protegida)
    def descripcion_api(request: Request) -> dict:
        """Descripción de la API, con la misma autenticación que el resto (SPEC-005 FR-006)."""
        return request.app.openapi()

    # La PWA, la última: su montaje en «/» recoge todo lo que no es de la API.
    app.state.pwa_dir = None
    pwa.montar(app, settings.pwa_dir)
    return app


def _google_connect(ctx, params, *, google: GoogleAuth) -> dict:
    ctx.report(progress=0, message="Esperando la autorización en el navegador…")
    status = google.connect()
    return {"email": status.email, "name": status.name}
