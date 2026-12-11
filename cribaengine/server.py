"""Arranque del servidor local.

Abre el socket en ``127.0.0.1`` (puerto libre si ``port=0``) y, antes de servir, escribe en stdout
una línea JSON que lee la app Tauri (T-120):

    {"event": "ready", "host": "127.0.0.1", "port": 54321, "token": "..."}

El token solo se incluye si lo generó el backend; si lo pasó Tauri por ``CRIBA_TOKEN``,
ya lo conoce y no se repite.
"""
import json
import os
import signal
import socket
import sys
import webbrowser

import uvicorn

from cribaengine.api.app import create_app
from cribaengine.core.acceso import borrar_motor_json, escribir_motor_json
from cribaengine.core.logging import setup_logging
from cribaengine.core.settings import Settings


def bind_socket(host: str, port: int) -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind((host, port))
    sock.listen(128)
    sock.set_inheritable(True)
    return sock


def ready_message(settings: Settings, port: int, token_from_env: bool) -> str:
    msg = {"event": "ready", "host": settings.host, "port": port}
    if not token_from_env:
        msg["token"] = settings.token
    return json.dumps(msg)


def _salir(signum, frame):  # noqa: ARG001
    raise SystemExit(0)


def serve(settings: Settings | None = None) -> None:
    token_from_env = "CRIBA_TOKEN" in os.environ
    settings = settings or Settings.cargar()
    log = setup_logging(settings)
    settings.registrar_avisos(log)
    log.info("Perfil %s · módulos pedidos: %s", settings.perfil,
             ", ".join(k for k, v in settings.modulos.model_dump().items() if v) or "ninguno")
    sock = bind_socket(settings.host, settings.port)
    port = sock.getsockname()[1]

    app = create_app(settings)
    enlace = f"http://127.0.0.1:{port}/acceso/{app.state.enlaces.nuevo()}"
    escribir_motor_json(settings.data_dir, port, settings.token)  # para «criba abrir» (ADR-C04)

    print(ready_message(settings, port, token_from_env), flush=True)
    log.info("Motor escuchando en http://%s:%d", settings.host, port)
    if settings.abrir_navegador:
        log.info("Abriendo Criba en el navegador…")
        webbrowser.open(enlace)
    else:
        print(f"Abre Criba con este enlace (vale una vez, 5 minutos): {enlace}", file=sys.stderr, flush=True)

    config = uvicorn.Config(app, log_config=None, log_level=settings.log_level.lower())
    # uvicorn captura SIGTERM, cierra y luego lo vuelve a lanzar con el manejador previo. Con el de
    # serie (POSIX) el proceso muere sin pasar por el finally y motor.json se queda. Con este, el
    # reenvío se convierte en SystemExit y la limpieza sí se ejecuta.
    signal.signal(signal.SIGTERM, _salir)
    try:
        uvicorn.Server(config).run(sockets=[sock])
    finally:
        sock.close()
        borrar_motor_json(settings.data_dir)


if __name__ == "__main__":
    sys.exit(serve())
