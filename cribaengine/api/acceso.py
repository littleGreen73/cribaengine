"""Rutas del acceso de la PWA (SPEC-003 FR-007, FR-009).

``GET /acceso/{nonce}`` no pide autenticación: canjea el enlace de un solo uso por la cookie
de sesión y lleva a la PWA. ``POST /api/v1/acceso/enlace`` (con token) da un enlace nuevo:
lo usa ``criba abrir``.
"""
from fastapi import APIRouter, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel

from cribaengine.core.acceso import COOKIE, SESION_DIAS

publico = APIRouter(include_in_schema=False)
api = APIRouter(prefix="/acceso", tags=["acceso"])

PAGINA_NO_VALIDO = """<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Enlace no válido · Criba</title>
<style>:root{color-scheme:light dark;font-family:-apple-system,"Segoe UI",system-ui,sans-serif}
body{margin:0;min-height:100vh;display:grid;place-items:center;padding:16px}
main{max-width:30rem;border:1px solid #8884;border-radius:14px;padding:20px 22px}
code{background:#8882;padding:1px 6px;border-radius:6px}</style></head>
<body><main><h1>Este enlace ya no vale</h1>
<p>Los enlaces de acceso a Criba sirven una sola vez y durante 5 minutos.</p>
<p>Para entrar, abre una terminal en este ordenador y escribe <code>criba abrir</code>.</p>
</main></body></html>"""


class Enlace(BaseModel):
    url: str
    caduca_en_segundos: int


def url_de_acceso(request: Request, nonce: str) -> str:
    return str(request.base_url).rstrip("/") + f"/acceso/{nonce}"


@publico.get("/acceso/{nonce}")
def canjear(nonce: str, request: Request):
    st = request.app.state
    if not st.enlaces.canjear(nonce):
        return HTMLResponse(PAGINA_NO_VALIDO, status_code=status.HTTP_401_UNAUTHORIZED)
    respuesta = RedirectResponse("/", status_code=status.HTTP_303_SEE_OTHER)
    respuesta.set_cookie(COOKIE, st.sesiones.crear(), max_age=SESION_DIAS * 24 * 3600,
                         httponly=True, samesite="strict", path="/")
    return respuesta


@api.post("/enlace", response_model=Enlace)
def nuevo_enlace(request: Request) -> Enlace:
    return Enlace(url=url_de_acceso(request, request.app.state.enlaces.nuevo()), caduca_en_segundos=300)
