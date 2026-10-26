"""Aplicación FastAPI del backend (TEC-01 §1.5)."""
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from photonlocal import __version__
from photonlocal.api import health
from photonlocal.api.auth import require_token
from photonlocal.core.db import Database
from photonlocal.core.settings import Settings

# Orígenes de la ventana Tauri (macOS / Windows) y del servidor de desarrollo de Vite.
ALLOWED_ORIGINS = ["tauri://localhost", "http://tauri.localhost", "http://localhost:1420"]


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    app = FastAPI(title="PhotonLocal backend", version=__version__,
                  dependencies=[Depends(require_token)],
                  docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    app.state.db = Database(settings.db_path)
    app.state.db.migrate()
    app.add_middleware(CORSMiddleware, allow_origins=ALLOWED_ORIGINS,
                       allow_methods=["*"], allow_headers=["*"])
    app.include_router(health.router)
    return app
