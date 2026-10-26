"""Ajustes del backend.

Se leen de variables de entorno con el prefijo ``PHOTONLOCAL_`` (p. ej. ``PHOTONLOCAL_TOKEN``,
``PHOTONLOCAL_DATA_DIR``). La app Tauri arranca el backend pasando el token por entorno (ADR-01).
"""
import os
import secrets
import sys
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

APP_NAME = "PhotonLocal"


def default_data_dir() -> Path:
    """Carpeta de datos de la app según el sistema (base de datos, logs)."""
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / APP_NAME
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / APP_NAME


def default_cache_dir() -> Path:
    """Carpeta de caché (staging de Takeout, miniaturas de Drive)."""
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / APP_NAME
    if sys.platform == "win32":
        return default_data_dir() / "Cache"
    return Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / APP_NAME


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PHOTONLOCAL_")

    host: str = "127.0.0.1"
    port: int = 0  # 0 = puerto libre elegido al arrancar
    token: str = Field(default_factory=lambda: secrets.token_urlsafe(32), repr=False)
    data_dir: Path = Field(default_factory=default_data_dir)
    cache_dir: Path = Field(default_factory=default_cache_dir)
    log_level: str = "INFO"

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "photonlocal.db"
