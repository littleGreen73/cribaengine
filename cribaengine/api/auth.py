"""Autenticación de la API (SPEC-003 FR-009).

Vale cualquiera de las dos:

* el **token de la sesión del motor**, en ``Authorization: Bearer <token>`` o, para ``EventSource``
  (SSE), que no permite cabeceras, en ``?token=``. Lo usan la CLI y las integraciones;
* la **cookie de sesión** que deja el enlace de un solo uso. La usa la PWA.
"""
import secrets

from fastapi import Request, status

from cribaengine.api.errores import ErrorApi
from cribaengine.core.acceso import COOKIE


def require_token(request: Request) -> None:
    expected: str = request.app.state.settings.token
    header = request.headers.get("authorization", "")
    supplied = header[7:] if header.lower().startswith("bearer ") else request.query_params.get("token", "")
    if supplied and secrets.compare_digest(supplied, expected):
        return
    if request.app.state.sesiones.valida(request.cookies.get(COOKIE)):
        return
    raise ErrorApi(status.HTTP_401_UNAUTHORIZED, "no_autenticado",
                   "Falta el token o la sesión no es válida. Abre Criba con «criba abrir».",
                   {"WWW-Authenticate": "Bearer"})
