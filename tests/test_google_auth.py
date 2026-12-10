"""T-106 · OAuth de Google. Hecho cuando (CA-01): conectar y desconectar; el token, en el almacén seguro.

Google se simula: ningún test abre el navegador, sale a Internet ni toca el almacén real del sistema.
"""
import json
from datetime import datetime, timedelta

import pytest
from google.auth.exceptions import RefreshError
from google.oauth2.credentials import Credentials

from cribaengine.core.db import Database
from cribaengine.core.repositories import SettingsRepository
from cribaengine.core.secret_store import MemoryStore
from cribaengine.sources import google_auth
from cribaengine.sources.google_auth import CLIENT_KEY, TOKEN_KEY, GoogleAuth, NotConnected
from tests.conftest import TOKEN

CLIENT = {"installed": {"client_id": "123-abc.apps.googleusercontent.com", "client_secret": "GOCSPX-secreto",
                        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                        "token_uri": "https://oauth2.googleapis.com/token",
                        "redirect_uris": ["http://localhost"]}}


def fake_creds(expired: bool = False) -> Credentials:
    return Credentials(token="ya29.acceso", refresh_token="1//renovacion",
                       client_id="123-abc.apps.googleusercontent.com", client_secret="GOCSPX-secreto",
                       token_uri="https://oauth2.googleapis.com/token", scopes=google_auth.SCOPES,
                       expiry=datetime.utcnow() + timedelta(hours=-1 if expired else 1))


class FakeFlow:
    calls: list[dict] = []

    def __init__(self, creds):
        self.creds = creds

    def run_local_server(self, **kwargs):
        FakeFlow.calls.append(kwargs)
        return self.creds


@pytest.fixture
def fake_google(monkeypatch):
    """Simula la pantalla de Google, la consulta de la cuenta y la revocación."""
    FakeFlow.calls = []
    state = {"revoked": []}
    monkeypatch.setattr(google_auth.InstalledAppFlow, "from_client_config",
                        classmethod(lambda cls, config, scopes: FakeFlow(fake_creds())))
    monkeypatch.setattr(google_auth, "fetch_account", lambda creds: ("luis@gmail.com", "Luis Miguel"))
    monkeypatch.setattr(google_auth.requests, "post",
                        lambda url, params, timeout: state["revoked"].append(params["token"]))
    return state


@pytest.fixture
def secrets() -> MemoryStore:
    return MemoryStore()


@pytest.fixture
def auth(tmp_path, secrets) -> GoogleAuth:
    db = Database(tmp_path / "criba.db")
    db.migrate()
    return GoogleAuth(secrets, SettingsRepository(db))


@pytest.fixture
def client_json(tmp_path):
    path = tmp_path / "client_secret_123.json"
    path.write_text(json.dumps(CLIENT), encoding="utf-8")
    return path


# --- cliente OAuth --------------------------------------------------------------

def test_importar_cliente_lo_guarda_en_el_almacen(auth, secrets, client_json):
    assert auth.import_client_secret(client_json) == "123-abc.apps.googleusercontent.com"
    assert json.loads(secrets.get(CLIENT_KEY))["installed"]["client_secret"] == "GOCSPX-secreto"
    assert auth.status().client_configured and not auth.status().connected


@pytest.mark.parametrize("content", ["no es json", json.dumps({"web": CLIENT["installed"]}),
                                     json.dumps({"installed": {"client_id": "x"}})])
def test_rechaza_clientes_no_validos(auth, tmp_path, content):
    path = tmp_path / "malo.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ValueError):
        auth.import_client_secret(path)


def test_conectar_sin_cliente(auth):
    with pytest.raises(NotConnected, match="cliente OAuth"):
        auth.connect()


# --- conectar / desconectar (CA-01) -------------------------------------------------

def test_conectar_guarda_token_y_cuenta(auth, secrets, client_json, fake_google):
    auth.import_client_secret(client_json)
    status = auth.connect(open_browser=False)
    assert status.connected and status.email == "luis@gmail.com"
    token = json.loads(secrets.get(TOKEN_KEY))
    assert token["refresh_token"] == "1//renovacion"
    assert "client_secret" not in token  # el secreto del cliente no se duplica en el token
    assert FakeFlow.calls[0]["port"] == 0 and FakeFlow.calls[0]["host"] == "localhost"


def test_desconectar_revoca_y_borra(auth, secrets, client_json, fake_google):
    auth.import_client_secret(client_json)
    auth.connect(open_browser=False)
    status = auth.disconnect()
    assert not status.connected and status.email is None
    assert secrets.get(TOKEN_KEY) is None
    assert fake_google["revoked"] == ["1//renovacion"]
    assert status.client_configured  # el cliente OAuth se conserva


def test_desconectar_sin_red_borra_en_local(auth, secrets, client_json, fake_google, monkeypatch):
    auth.import_client_secret(client_json)
    auth.connect(open_browser=False)

    def sin_red(*a, **k):
        raise google_auth.requests.ConnectionError("sin red")

    monkeypatch.setattr(google_auth.requests, "post", sin_red)
    assert not auth.disconnect().connected


def test_conectar_sin_refresh_token_falla(auth, client_json, fake_google, monkeypatch):
    creds = fake_creds()
    creds._refresh_token = None
    monkeypatch.setattr(google_auth.InstalledAppFlow, "from_client_config",
                        classmethod(lambda cls, c, s: FakeFlow(creds)))
    auth.import_client_secret(client_json)
    with pytest.raises(RuntimeError):
        auth.connect(open_browser=False)
    assert not auth.status().connected


# --- uso posterior de las credenciales ------------------------------------------------

def test_credenciales_validas_sin_renovar(auth, client_json, fake_google):
    auth.import_client_secret(client_json)
    auth.connect(open_browser=False)
    creds = auth.credentials()
    assert creds.token == "ya29.acceso" and creds.client_secret == "GOCSPX-secreto"


def test_renueva_el_token_caducado(auth, secrets, client_json, fake_google, monkeypatch):
    auth.import_client_secret(client_json)
    auth.connect(open_browser=False)
    auth._save_token(fake_creds(expired=True))

    def refresh(self, request):
        self.token = "ya29.nuevo"
        self.expiry = datetime.utcnow() + timedelta(hours=1)

    monkeypatch.setattr(Credentials, "refresh", refresh)
    assert auth.credentials().token == "ya29.nuevo"
    assert json.loads(secrets.get(TOKEN_KEY))["token"] == "ya29.nuevo"


def test_sesion_caducada_pide_reconectar(auth, secrets, client_json, fake_google, monkeypatch):
    """Modo Prueba: a los 7 días Google rechaza la renovación (invalid_grant)."""
    auth.import_client_secret(client_json)
    auth.connect(open_browser=False)
    auth._save_token(fake_creds(expired=True))

    def refresh(self, request):
        raise RefreshError("invalid_grant: Token has been expired or revoked.")

    monkeypatch.setattr(Credentials, "refresh", refresh)
    with pytest.raises(NotConnected, match="caducado"):
        auth.credentials()
    assert secrets.get(TOKEN_KEY) is None


def test_sin_cuenta_conectada(auth, client_json):
    auth.import_client_secret(client_json)
    with pytest.raises(NotConnected):
        auth.credentials()


# --- API -------------------------------------------------------------------------------

def test_api_google(client, client_json, fake_google):
    h = {"Authorization": f"Bearer {TOKEN}"}
    assert client.get("/api/v1/fuentes/google/estado", headers=h).json() == {
        "cliente_configurado": False, "conectado": False, "correo": None, "nombre": None}
    assert client.post("/api/v1/fuentes/google/conectar", headers=h).status_code == 409  # sin cliente

    r = client.post("/api/v1/fuentes/google/cliente", json={"ruta": str(client_json)}, headers=h)
    assert r.status_code == 200 and r.json()["cliente_id"].startswith("123-abc")

    job = client.post("/api/v1/fuentes/google/conectar", headers=h).json()
    done = client.app.state.jobs.wait(job["id"], timeout=10)
    assert done.status == "DONE" and done.result["email"] == "luis@gmail.com"
    assert client.get("/api/v1/fuentes/google/estado", headers=h).json()["conectado"] is True

    assert client.post("/api/v1/fuentes/google/desconectar", headers=h).json()["conectado"] is False


def test_api_cliente_no_valido(client, tmp_path):
    bad = tmp_path / "x.json"
    bad.write_text("{}", encoding="utf-8")
    r = client.post("/api/v1/fuentes/google/cliente", json={"ruta": str(bad)},
                    headers={"Authorization": f"Bearer {TOKEN}"})
    assert r.status_code == 422
