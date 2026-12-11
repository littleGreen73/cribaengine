"""T-010 · SPEC-003 FR-007/FR-009: enlace de un solo uso, cookie de sesión y motor.json."""
import json
import os
import subprocess
import sys
import time

import httpx

from cribaengine.core.acceso import COOKIE, Enlaces, Sesiones, borrar_motor_json, escribir_motor_json, leer_motor_json
from cribaengine.core.db import Database
from tests.conftest import TOKEN

AUTH = {"Authorization": f"Bearer {TOKEN}"}


def test_el_enlace_vale_una_sola_vez(client):
    url = client.post("/api/v1/acceso/enlace", headers=AUTH).json()["url"]
    ruta = url[url.index("/acceso/"):]
    r = client.get(ruta, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/"
    cookie = r.headers["set-cookie"]
    assert f"{COOKIE}=" in cookie and "HttpOnly" in cookie and "samesite=strict" in cookie.lower()
    # segunda vez: no da acceso y explica cómo pedir otro
    client.cookies.clear()
    r2 = client.get(ruta, follow_redirects=False)
    assert r2.status_code == 401 and "criba abrir" in r2.text and COOKIE not in r2.headers.get("set-cookie", "")


def test_la_cookie_da_acceso_a_la_api(client):
    url = client.post("/api/v1/acceso/enlace", headers=AUTH).json()["url"]
    client.get(url[url.index("/acceso/"):], follow_redirects=False)
    assert client.get("/api/v1/capacidades").status_code == 200  # sin token, con cookie


def test_sin_sesion_ni_token_401(client):
    client.cookies.set(COOKIE, "inventada")
    r = client.get("/api/v1/capacidades")
    assert r.status_code == 401 and r.json()["codigo"] == "no_autenticado"


def test_nonce_inventado_no_vale(client):
    assert client.get("/acceso/cualquiera", follow_redirects=False).status_code == 401


def test_el_enlace_caduca():
    reloj = [0.0]
    enlaces = Enlaces(duracion=300, reloj=lambda: reloj[0])
    nonce = enlaces.nuevo()
    reloj[0] = 301
    assert not enlaces.canjear(nonce)


def test_sesiones_se_guardan_como_hash(tmp_path):
    db = Database(tmp_path / "c.db")
    db.migrate()
    valor = Sesiones(db).crear()
    with db.connect() as conn:
        guardados = [r[0] for r in conn.execute("SELECT hash FROM sesiones")]
    assert valor not in guardados and len(guardados) == 1
    assert Sesiones(db).valida(valor) and not Sesiones(db).valida("otra")


def test_sesion_caducada_no_vale(tmp_path):
    db = Database(tmp_path / "c.db")
    db.migrate()
    valor = Sesiones(db, dias=-1).crear()
    assert not Sesiones(db).valida(valor)


def test_motor_json(tmp_path):
    ruta = escribir_motor_json(tmp_path, 1234, "tok")
    assert leer_motor_json(tmp_path) == {"puerto": 1234, "pid": os.getpid(), "token": "tok"}
    if sys.platform != "win32":
        assert oct(ruta.stat().st_mode & 0o777) == "0o600"
    borrar_motor_json(tmp_path)
    assert leer_motor_json(tmp_path) is None


def test_serve_escribe_motor_json_y_criba_abrir_pide_enlace(tmp_path):
    env = {**os.environ, "CRIBA_TOKEN": "tok", "CRIBA_DATA_DIR": str(tmp_path), "CRIBA_ABRIR_NAVEGADOR": "0",
           "BROWSER": "true" if sys.platform != "win32" else ""}
    proc = subprocess.Popen([sys.executable, "-m", "cribaengine", "serve"], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        ready = json.loads(proc.stdout.readline())
        motor = leer_motor_json(tmp_path)
        assert motor["puerto"] == ready["port"] and motor["token"] == "tok"
        r = httpx.post(f"http://127.0.0.1:{ready['port']}/api/v1/acceso/enlace",
                       headers={"Authorization": "Bearer tok"}, timeout=10)
        assert r.json()["url"].startswith(f"http://127.0.0.1:{ready['port']}/acceso/")
    finally:
        proc.terminate()
        proc.wait(timeout=10)
    time.sleep(0.2)
    # En Windows terminate() mata el proceso sin pasar por el finally; en POSIX se borra.
    if sys.platform != "win32":
        assert leer_motor_json(tmp_path) is None
