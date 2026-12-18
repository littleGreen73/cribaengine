"""Análisis local de fotos para la PWA; las salidas solo se sirven por ID de trabajo."""
import re
import zipfile
from pathlib import Path

from fastapi import APIRouter, Request, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from cribaengine.api.errores import ErrorApi, no_encontrado
from cribaengine.api.esquemas import Trabajo
from cribaengine.core.jobs import JobContext
from cribaengine.core.models import Job, JobStatus
from cribaengine.photos import criba

router = APIRouter(prefix="/criba-local", tags=["criba-local"])

_ID_TRABAJO = re.compile(r"^[0-9a-f]{32}$")
_MINIATURA = re.compile(r"^[0-9a-f]{20}\.jpg$")
_ARCHIVOS = {
    "informe.html": ("text/html; charset=utf-8", False),
    "criba.csv": ("text/csv; charset=utf-8", True),
    "resumen.json": ("application/json", True),
}


class PeticionAnalisis(BaseModel):
    rutas: list[str] = Field(min_length=1, max_length=20,
                             description="Carpetas de fotos o ZIP de Google Takeout")


def _dentro(ruta: Path, raiz: Path) -> bool:
    return ruta == raiz or raiz in ruta.parents


def _validar_rutas(rutas: list[str], carpeta_salida: Path) -> list[Path]:
    salida = carpeta_salida.resolve()
    normalizadas = []
    vistas = set()
    for valor in rutas:
        if not valor.strip():
            raise ErrorApi(status.HTTP_422_UNPROCESSABLE_CONTENT, "origen_no_valido",
                           "Cada origen debe ser una carpeta existente o un ZIP de Google Takeout legible")
        try:
            ruta = Path(valor).expanduser().resolve(strict=True)
        except (OSError, RuntimeError, ValueError):
            raise ErrorApi(status.HTTP_422_UNPROCESSABLE_CONTENT, "origen_no_valido",
                           "Cada origen debe ser una carpeta existente o un ZIP de Google Takeout legible") from None
        if ruta == ruta.parent:
            raise ErrorApi(status.HTTP_422_UNPROCESSABLE_CONTENT, "origen_no_valido",
                           "No se puede analizar la raíz de una unidad o del sistema")
        if _dentro(ruta, salida) or _dentro(salida, ruta):
            raise ErrorApi(status.HTTP_422_UNPROCESSABLE_CONTENT, "origen_no_valido",
                           "El origen no puede contener ni estar dentro de la carpeta de resultados de Criba")
        if ruta.is_dir():
            pass
        elif not ruta.is_file() or not zipfile.is_zipfile(ruta):
            raise ErrorApi(status.HTTP_422_UNPROCESSABLE_CONTENT, "origen_no_valido",
                           "Cada origen debe ser una carpeta existente o un ZIP de Google Takeout legible")
        if ruta not in vistas:
            normalizadas.append(ruta)
            vistas.add(ruta)
    return normalizadas


def ejecutar_analisis(ctx: JobContext, params: dict, *, data_dir: Path) -> dict:
    """Handler del job CribaLocal: conserva los originales y persiste solo sus resultados."""
    carpeta_salida = (data_dir / "criba-local").resolve()
    rutas = _validar_rutas(params["rutas"], carpeta_salida)
    carpeta_salida.mkdir(parents=True, exist_ok=True)
    salida = carpeta_salida / ctx.job_id
    if salida.exists() or salida.is_symlink():
        raise RuntimeError("Ya existe una carpeta de resultados para este trabajo")
    salida.mkdir()
    salida_resuelta = salida.resolve(strict=True)
    if not _dentro(salida_resuelta, carpeta_salida):
        raise RuntimeError("La carpeta de resultados está fuera del directorio local de Criba")

    def reportar(avance: float, mensaje: str) -> None:
        ctx.check_cancelled()
        ctx.report(progress=avance, message=mensaje)

    resumen = criba.ejecutar(rutas, salida, progreso=reportar)
    return {"resumen": resumen, "archivos": _enlaces(ctx.job_id)}


def _enlaces(trabajo_id: str) -> dict[str, str]:
    base = f"/api/v1/criba-local/{trabajo_id}/archivos"
    return {
        "informe": f"{base}/informe.html",
        "csv": f"{base}/criba.csv",
        "resumen": f"{base}/resumen.json",
    }


def _buscar_trabajo(request: Request, trabajo_id: str) -> Job:
    if not _ID_TRABAJO.fullmatch(trabajo_id):
        raise no_encontrado("trabajo")
    job = request.app.state.jobs.get(trabajo_id)
    if job is None or job.type != "criba_local":
        raise no_encontrado("trabajo")
    if job.status is not JobStatus.DONE:
        raise ErrorApi(status.HTTP_409_CONFLICT, "resultados_no_disponibles",
                       "Los resultados estarán disponibles cuando termine el análisis")
    return job


def _carpeta_trabajo(request: Request, job: Job) -> Path:
    raiz = (request.app.state.settings.data_dir / "criba-local").resolve()
    carpeta = (raiz / job.id).resolve()
    if not _dentro(carpeta, raiz) or not carpeta.is_dir():
        raise no_encontrado("resultado")
    return carpeta


@router.post("/analisis", status_code=status.HTTP_202_ACCEPTED, response_model=Trabajo)
def iniciar(peticion: PeticionAnalisis, request: Request) -> Trabajo:
    _validar_rutas(peticion.rutas, request.app.state.settings.data_dir / "criba-local")
    job = request.app.state.jobs.submit("criba_local", {"rutas": peticion.rutas})
    return Trabajo.de(job)


@router.get("/{trabajo_id}/resultados")
def resultados(trabajo_id: str, request: Request) -> dict:
    job = _buscar_trabajo(request, trabajo_id)
    _carpeta_trabajo(request, job)
    resumen = (job.result or {}).get("resumen")
    if not isinstance(resumen, dict):
        raise no_encontrado("resultado")
    return {"trabajo_id": job.id, "resumen": resumen, "archivos": _enlaces(job.id)}


@router.get("/{trabajo_id}/archivos/{nombre}", name="archivo_criba")
def archivo(trabajo_id: str, nombre: str, request: Request) -> FileResponse:
    job = _buscar_trabajo(request, trabajo_id)
    carpeta = _carpeta_trabajo(request, job)
    formato = _ARCHIVOS.get(nombre)
    if formato is None:
        raise no_encontrado("archivo")
    ruta = (carpeta / nombre).resolve()
    if not _dentro(ruta, carpeta) or not ruta.is_file():
        raise no_encontrado("archivo")
    media_type, descarga = formato
    return FileResponse(ruta, media_type=media_type, filename=nombre if descarga else None)


@router.get("/{trabajo_id}/archivos/miniaturas/{nombre}", name="miniatura_criba")
def miniatura(trabajo_id: str, nombre: str, request: Request) -> FileResponse:
    job = _buscar_trabajo(request, trabajo_id)
    carpeta = _carpeta_trabajo(request, job)
    if not _MINIATURA.fullmatch(nombre):
        raise no_encontrado("archivo")
    raiz_miniaturas = carpeta / "miniaturas"
    raiz_miniaturas_resuelta = raiz_miniaturas.resolve()
    if not _dentro(raiz_miniaturas_resuelta, carpeta):
        raise no_encontrado("archivo")
    ruta = (raiz_miniaturas / nombre).resolve()
    if not _dentro(ruta, raiz_miniaturas_resuelta) or not ruta.is_file():
        raise no_encontrado("archivo")
    return FileResponse(ruta, media_type="image/jpeg")
