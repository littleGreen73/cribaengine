"""Configuración de logs: consola (stderr) y fichero rotativo en ``<data_dir>/logs``.

Los logs van a stderr porque stdout queda reservado para el mensaje de arranque que lee Tauri.
"""
import logging
from logging.handlers import RotatingFileHandler

from cribaengine.core.settings import Settings

FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"


def setup_logging(settings: Settings) -> logging.Logger:
    logger = logging.getLogger("cribaengine")
    logger.setLevel(settings.log_level.upper())
    logger.handlers.clear()
    logger.propagate = False

    console = logging.StreamHandler()  # stderr
    console.setFormatter(logging.Formatter(FORMAT))
    logger.addHandler(console)

    settings.logs_dir.mkdir(parents=True, exist_ok=True)
    file = RotatingFileHandler(settings.logs_dir / "backend.log", maxBytes=2_000_000,
                               backupCount=3, encoding="utf-8")
    file.setFormatter(logging.Formatter(FORMAT))
    logger.addHandler(file)
    return logger
