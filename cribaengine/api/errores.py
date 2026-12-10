"""Errores de la API en español con un código propio y estable (SPEC-005 FR-004).

Toda respuesta de error tiene la forma ``{"codigo": "...", "mensaje": "..."}``.
"""
from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class ErrorApi(Exception):
    def __init__(self, estado: int, codigo: str, mensaje: str, cabeceras: dict[str, str] | None = None):
        super().__init__(mensaje)
        self.estado, self.codigo, self.mensaje, self.cabeceras = estado, codigo, mensaje, cabeceras


def no_encontrado(que: str) -> ErrorApi:
    return ErrorApi(status.HTTP_404_NOT_FOUND, f"{que}_no_encontrado", f"No existe ese {que.replace('_', ' ')}")


_POR_ESTADO = {
    404: ("ruta_no_encontrada", "La ruta no existe en esta versión de la API"),
    405: ("metodo_no_permitido", "Esa ruta no admite este método"),
    401: ("no_autenticado", "Falta la autenticación o no es válida"),
}

_MOTIVOS = {
    "missing": "falta",
    "too_short": "no puede estar vacío",
    "greater_than_equal": "es demasiado pequeño",
    "less_than_equal": "es demasiado grande",
    "int_parsing": "debe ser un número entero",
    "float_parsing": "debe ser un número",
    "bool_parsing": "debe ser true o false",
    "string_type": "debe ser un texto",
    "list_type": "debe ser una lista",
    "json_invalid": "el cuerpo no es JSON válido",
    "model_attributes_type": "debe ser un objeto JSON",
}


def _respuesta(estado: int, codigo: str, mensaje: str, cabeceras: dict | None = None) -> JSONResponse:
    return JSONResponse({"codigo": codigo, "mensaje": mensaje}, status_code=estado, headers=cabeceras)


def registrar(app: FastAPI) -> None:
    @app.exception_handler(ErrorApi)
    async def _error_api(_: Request, exc: ErrorApi) -> JSONResponse:
        return _respuesta(exc.estado, exc.codigo, exc.mensaje, exc.cabeceras)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        codigo, mensaje = _POR_ESTADO.get(exc.status_code, ("error", "La petición no se pudo atender"))
        return _respuesta(exc.status_code, codigo, mensaje, getattr(exc, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def _validacion(_: Request, exc: RequestValidationError) -> JSONResponse:
        partes = []
        for err in exc.errors():
            campo = ".".join(str(p) for p in err["loc"] if p not in ("body", "query", "path")) or "cuerpo"
            partes.append(f"{campo} ({_MOTIVOS.get(err['type'], 'valor no válido')})")
        return _respuesta(status.HTTP_422_UNPROCESSABLE_CONTENT, "datos_no_validos",
                          "Faltan datos o no son válidos: " + "; ".join(partes))
