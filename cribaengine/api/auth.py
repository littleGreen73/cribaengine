"""Token por sesión (ADR-01): toda petición debe traer el token que la app Tauri pasó al backend.

Se acepta en la cabecera ``Authorization: Bearer <token>`` o, para ``EventSource`` (SSE), que no
permite cabeceras, en el parámetro ``?token=``.
"""
import secrets

from fastapi import HTTPException, Request, status


def require_token(request: Request) -> None:
    expected: str = request.app.state.settings.token
    header = request.headers.get("authorization", "")
    supplied = header[7:] if header.lower().startswith("bearer ") else request.query_params.get("token", "")
    if not supplied or not secrets.compare_digest(supplied, expected):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token no válido",
                            headers={"WWW-Authenticate": "Bearer"})
