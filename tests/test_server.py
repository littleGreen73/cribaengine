"""Arranque real del servidor en un proceso aparte, como lo hará la app Tauri (T-120)."""
import json
import os
import subprocess
import sys

import httpx

from cribaengine.core.settings import Settings
from cribaengine.server import bind_socket, ready_message


def test_puerto_libre():
    sock = bind_socket("127.0.0.1", 0)
    try:
        assert sock.getsockname()[1] > 0
    finally:
        sock.close()


def test_mensaje_ready_oculta_token_si_viene_de_tauri():
    s = Settings(token="t")
    assert "token" not in json.loads(ready_message(s, 1234, token_from_env=True))
    assert json.loads(ready_message(s, 1234, token_from_env=False))["token"] == "t"


def test_serve_de_principio_a_fin(tmp_path):
    env = {**os.environ, "CRIBA_TOKEN": "tok", "CRIBA_DATA_DIR": str(tmp_path), "CRIBA_ABRIR_NAVEGADOR": "0"}
    proc = subprocess.Popen([sys.executable, "-m", "cribaengine", "serve"], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        ready = json.loads(proc.stdout.readline())
        assert ready["event"] == "ready" and "token" not in ready
        url = f"http://127.0.0.1:{ready['port']}/api/v1/estado"
        assert httpx.get(url, headers={"Authorization": "Bearer tok"}, timeout=10).json()["estado"] == "ok"
        assert httpx.get(url, timeout=10).status_code == 401
    finally:
        proc.terminate()
        proc.wait(timeout=10)
