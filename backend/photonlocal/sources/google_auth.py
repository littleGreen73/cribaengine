"""Conexión con Google (RF-01, T-106): OAuth 2.0 de app de escritorio con redirección local.

* El JSON del cliente OAuth (``client_secret_*.json``) se importa una vez y se guarda en el almacén
  seguro del sistema; el fichero se puede borrar después.
* Al conectar se abre el navegador con la pantalla oficial de Google y se recibe la respuesta en
  ``http://localhost:<puerto libre>``. La app nunca ve la contraseña.
* Del token solo se guarda lo imprescindible (token de acceso, de renovación, caducidad y
  permisos), también en el almacén seguro. El correo de la cuenta va a ``settings`` (no es secreto).
* Con la app en modo Prueba, Google caduca la renovación a los 7 días: entonces
  ``credentials()`` lanza ``NotConnected`` y hay que volver a conectar.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import requests
from google.auth.exceptions import RefreshError
from google.auth.transport.requests import AuthorizedSession, Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

from photonlocal.core.repositories import SettingsRepository
from photonlocal.core.secret_store import SecretStore

log = logging.getLogger(__name__)

# Solo lectura de Drive (D-05). El permiso para la papelera (``drive``) se añade en T-118.
SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]
CLIENT_KEY = "google_client"
TOKEN_KEY = "google_token"
ACCOUNT_SETTING = "google_account"
ABOUT_URL = "https://www.googleapis.com/drive/v3/about?fields=user(emailAddress,displayName)"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
CONNECT_TIMEOUT_SECONDS = 300


class NotConnected(Exception):
    """No hay cuenta de Google conectada, o la sesión caducó y hay que volver a conectar."""


@dataclass
class GoogleStatus:
    client_configured: bool
    connected: bool
    email: str | None = None
    name: str | None = None


class GoogleAuth:
    def __init__(self, secrets: SecretStore, settings: SettingsRepository):
        self.secrets = secrets
        self.settings = settings

    # --- cliente OAuth --------------------------------------------------------------

    def import_client_secret(self, path: Path) -> str:
        """Guarda el JSON del cliente OAuth "App de escritorio". Devuelve el Client ID."""
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ValueError(f"No se puede leer el JSON del cliente: {exc}") from exc
        installed = data.get("installed") if isinstance(data, dict) else None
        if not installed or not installed.get("client_id") or not installed.get("client_secret"):
            raise ValueError('El JSON no es de un cliente OAuth de tipo "App de escritorio"')
        self.secrets.set(CLIENT_KEY, json.dumps({"installed": installed}))
        return installed["client_id"]

    def _client_config(self) -> dict[str, Any]:
        raw = self.secrets.get(CLIENT_KEY)
        if not raw:
            raise NotConnected("Falta el cliente OAuth de Google: impórtalo primero en Ajustes")
        return json.loads(raw)

    # --- estado ----------------------------------------------------------------------

    def status(self) -> GoogleStatus:
        account = self.settings.get(ACCOUNT_SETTING) or {}
        return GoogleStatus(client_configured=self.secrets.get(CLIENT_KEY) is not None,
                            connected=self.secrets.get(TOKEN_KEY) is not None,
                            email=account.get("email"), name=account.get("name"))

    # --- conectar / desconectar ----------------------------------------------------------

    def connect(self, open_browser: bool = True) -> GoogleStatus:
        """Abre el navegador y espera la autorización (bloquea: se lanza como job)."""
        flow = InstalledAppFlow.from_client_config(self._client_config(), SCOPES)
        creds = flow.run_local_server(host="localhost", port=0, open_browser=open_browser,
                                      timeout_seconds=CONNECT_TIMEOUT_SECONDS,
                                      authorization_prompt_message="",
                                      success_message="PhotonLocal ya está conectado con Google. "
                                                      "Puedes cerrar esta pestaña.")
        if creds is None or not creds.refresh_token:
            raise RuntimeError("Google no ha devuelto la autorización (¿tiempo agotado?)")
        self._save_token(creds)
        email, name = fetch_account(creds)
        self.settings.set(ACCOUNT_SETTING, {"email": email, "name": name})
        log.info("Google conectado: %s", email)
        return self.status()

    def disconnect(self) -> GoogleStatus:
        """Revoca el permiso en Google (si se puede) y borra el token y la cuenta."""
        raw = self.secrets.get(TOKEN_KEY)
        if raw:
            token = json.loads(raw)
            try:
                requests.post(REVOKE_URL, params={"token": token.get("refresh_token") or token.get("token")},
                              timeout=10)
            except requests.RequestException as exc:  # sin red: se borra igualmente en local
                log.warning("No se pudo revocar el permiso en Google: %s", exc)
        self.secrets.delete(TOKEN_KEY)
        self.settings.set(ACCOUNT_SETTING, None)
        return self.status()

    # --- credenciales para las llamadas a la API ------------------------------------------

    def credentials(self) -> Credentials:
        raw = self.secrets.get(TOKEN_KEY)
        if not raw:
            raise NotConnected("No hay ninguna cuenta de Google conectada")
        installed = self._client_config()["installed"]
        token = json.loads(raw)
        creds = Credentials(token=token.get("token"), refresh_token=token["refresh_token"],
                            token_uri=installed.get("token_uri", "https://oauth2.googleapis.com/token"),
                            client_id=installed["client_id"], client_secret=installed["client_secret"],
                            scopes=token.get("scopes", SCOPES),
                            expiry=datetime.fromisoformat(token["expiry"]) if token.get("expiry") else None)
        if not creds.valid:
            try:
                creds.refresh(Request())
            except RefreshError as exc:
                log.warning("La sesión de Google ha caducado: %s", exc)
                self.secrets.delete(TOKEN_KEY)
                raise NotConnected("La sesión de Google ha caducado: vuelve a conectar la cuenta") from exc
            self._save_token(creds)
        return creds

    def session(self) -> AuthorizedSession:
        """Sesión HTTP autorizada para llamar a las APIs de Google (renueva el token sola)."""
        return AuthorizedSession(self.credentials())

    def _save_token(self, creds: Credentials) -> None:
        # google-auth usa expiry sin zona horaria, en UTC
        self.secrets.set(TOKEN_KEY, json.dumps({
            "token": creds.token, "refresh_token": creds.refresh_token,
            "expiry": creds.expiry.isoformat() if creds.expiry else None,
            "scopes": list(creds.scopes or SCOPES)}))


def fetch_account(creds: Credentials) -> tuple[str | None, str | None]:
    """Correo y nombre de la cuenta, con el propio permiso de Drive (sin pedir más permisos)."""
    response = AuthorizedSession(creds).get(ABOUT_URL, timeout=15)
    response.raise_for_status()
    user = response.json().get("user", {})
    return user.get("emailAddress"), user.get("displayName")
