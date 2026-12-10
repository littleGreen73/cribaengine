"""Token por sesión: toda petición debe traer el token del motor.

Se acepta en la cabecera ``Authorization: Bearer <token>`` o, para ``EventSource`` (SSE), que no
permite cabeceras, en el parámetro ``?token=``. El acceso de la PWA con cookie llega con T-010.
"""
import secrets

from fastapi import Request, status

from cribaengine.api.errores import ErrorApi


def require_token(request: Request) -> None:
    expected: str = request.app.state.settings.token
    header = request.headers.get("authorization", "")
    supplied = header[7:] if header.lower().startswith("bearer ") else request.query_params.get("token", "")
    if not supplied or not secrets.compare_digest(supplied, expected):
        raise ErrorApi(status.HTTP_401_UNAUTHORIZED, "no_autenticado", "Falta el token o no es válido",
                       {"WWW-Authenticate": "Bearer"})
