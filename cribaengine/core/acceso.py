"""Acceso de la PWA (SPEC-003 FR-007 y FR-009, ADR-C03 y ADR-C04).

* **Enlace de un solo uso:** el motor genera un *nonce* que caduca a los 5 minutos y abre
  ``http://127.0.0.1:<puerto>/acceso/<nonce>``. Al canjearlo se invalida.
* **Sesión:** el canje deja una cookie ``HttpOnly`` y ``SameSite=Strict`` que vale 30 días. En
  SQLite (tabla ``sesiones``) solo se guarda el SHA-256 de su valor.
* **``motor.json``:** en la carpeta de datos, con el puerto, el PID y el token de arranque, para
  que ``criba abrir`` pida un enlace nuevo. Solo lo lee el usuario y se borra al parar.
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import stat
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from cribaengine.core.db import Database

NONCE_SEGUNDOS = 5 * 60
SESION_DIAS = 30
COOKIE = "criba_sesion"
MOTOR_JSON = "motor.json"


def _hash(valor: str) -> str:
    return hashlib.sha256(valor.encode()).hexdigest()


def _ahora() -> datetime:
    return datetime.now(UTC)


class Enlaces:
    """Nonces de un solo uso, en memoria: si el motor se reinicia, los pendientes dejan de valer."""

    def __init__(self, duracion: float = NONCE_SEGUNDOS, reloj=time.monotonic):
        self._duracion, self._reloj = duracion, reloj
        self._pendientes: dict[str, float] = {}
        self._lock = threading.Lock()

    def nuevo(self) -> str:
        nonce = secrets.token_urlsafe(32)
        with self._lock:
            ahora = self._reloj()
            self._pendientes = {h: c for h, c in self._pendientes.items() if c > ahora}
            self._pendientes[_hash(nonce)] = ahora + self._duracion
        return nonce

    def canjear(self, nonce: str) -> bool:
        """True una sola vez por nonce y solo antes de que caduque."""
        with self._lock:
            caduca = self._pendientes.pop(_hash(nonce), None)
        return caduca is not None and caduca > self._reloj()


class Sesiones:
    def __init__(self, db: Database, dias: int = SESION_DIAS):
        self.db, self.dias = db, dias

    def crear(self) -> str:
        valor = secrets.token_urlsafe(32)
        ahora = _ahora()
        with self.db.connect() as conn:
            conn.execute("DELETE FROM sesiones WHERE caduca_en <= ?", (ahora.isoformat(),))
            conn.execute("INSERT INTO sesiones (hash, creada_en, caduca_en) VALUES (?, ?, ?)",
                         (_hash(valor), ahora.isoformat(), (ahora + timedelta(days=self.dias)).isoformat()))
        return valor

    def valida(self, valor: str | None) -> bool:
        if not valor:
            return False
        ahora = _ahora().isoformat()
        with self.db.connect() as conn:
            cur = conn.execute("UPDATE sesiones SET ultimo_uso = ? WHERE hash = ? AND caduca_en > ?",
                               (ahora, _hash(valor), ahora))
            return cur.rowcount == 1


# ----------------------------------------------------------------------------- motor.json

def escribir_motor_json(data_dir: Path, puerto: int, token: str) -> Path:
    data_dir.mkdir(parents=True, exist_ok=True)
    ruta = data_dir / MOTOR_JSON
    contenido = json.dumps({"puerto": puerto, "pid": os.getpid(), "token": token})
    # Se crea ya solo para el usuario (en Windows, el permiso de la carpeta de datos es el del usuario).
    fd = os.open(ruta, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, stat.S_IRUSR | stat.S_IWUSR)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(contenido)
    return ruta


def leer_motor_json(data_dir: Path) -> dict | None:
    ruta = data_dir / MOTOR_JSON
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def borrar_motor_json(data_dir: Path) -> None:
    (data_dir / MOTOR_JSON).unlink(missing_ok=True)
