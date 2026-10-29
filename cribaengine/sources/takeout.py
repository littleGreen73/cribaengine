"""Origen Google Takeout (RF-04): uno o varios ZIP, o una carpeta ya descomprimida.

* **ZIP:** se extraen las fotos, los vídeos y sus ``.json`` de metadatos a una carpeta de staging,
  fichero a fichero y por bloques, sin cargar nada entero en memoria.
* **Carpeta:** no se copia nada; los elementos apuntan a los ficheros originales.

Los ``.json`` se dejan junto a cada foto, con la misma estructura de carpetas; al terminar de
extraer se lee de ellos la fecha real de cada foto (``takeout_metadata``, T-105). Cada fichero se
registra como ``MediaItem`` con ``source = takeout``; volver a ingerir el mismo Takeout no duplica.
"""
from __future__ import annotations

import logging
import shutil
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from cribaengine.core.jobs import JobContext
from cribaengine.core.models import Kind, MediaItem, Source
from cribaengine.core.repositories import MediaRepository
from cribaengine.sources.takeout_metadata import DateSource, resolve_taken_at

log = logging.getLogger(__name__)

PHOTO_EXTENSIONS = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".gif", ".webp", ".tif", ".tiff",
                    ".bmp", ".dng", ".cr2", ".cr3", ".nef", ".arw", ".raf", ".orf", ".rw2"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".3gp", ".mts", ".m2ts", ".webm", ".wmv"}
SIDECAR_EXTENSION = ".json"
JUNK_NAMES = {".ds_store", "thumbs.db", "desktop.ini"}

CHUNK = 1024 * 1024        # 1 MiB por lectura
DISK_MARGIN = 512 * 1024 * 1024  # deja al menos 512 MiB libres tras extraer
EXTRACT_SHARE = 0.95  # parte de la barra de progreso para extraer; el resto, para leer fechas
BATCH = 500  # elementos guardados por transacción


def classify(name: str) -> Kind | None:
    ext = PurePosixPath(name).suffix.lower()
    if ext in PHOTO_EXTENSIONS:
        return Kind.PHOTO
    if ext in VIDEO_EXTENSIONS:
        return Kind.VIDEO
    return None


def is_sidecar(name: str) -> bool:
    return PurePosixPath(name).suffix.lower() == SIDECAR_EXTENSION


def is_junk(inner: str) -> bool:
    parts = PurePosixPath(inner).parts
    return any(p == "__MACOSX" for p in parts) or PurePosixPath(inner).name.lower() in JUNK_NAMES


def safe_inner_path(inner: str) -> PurePosixPath | None:
    """Ruta relativa segura dentro del ZIP; ``None`` si intentaría salirse (zip slip)."""
    path = PurePosixPath(inner.replace("\\", "/"))
    if path.is_absolute() or ".." in path.parts or (path.parts and ":" in path.parts[0]):
        return None
    return path


@dataclass(frozen=True)
class TakeoutEntry:
    """Un fichero del Takeout, dentro de un ZIP o de una carpeta (``container``)."""
    container: Path
    is_zip: bool
    inner: str          # ruta relativa normalizada (barras /)
    member: str         # nombre exacto dentro del ZIP (o igual que ``inner`` en carpetas)
    size: int
    kind: Kind | None   # None = .json de metadatos

    @property
    def source_ref(self) -> str:
        if self.is_zip:
            return f"{self.container.name}::{self.inner}"
        return (self.container / self.inner).as_posix()


@dataclass
class ScanResult:
    entries: list[TakeoutEntry]
    skipped: list[str]  # rutas ignoradas: no multimedia, basura o inseguras

    @property
    def media(self) -> list[TakeoutEntry]:
        return [e for e in self.entries if e.kind is not None]

    @property
    def bytes_to_extract(self) -> int:
        return sum(e.size for e in self.entries if e.is_zip)


def scan(paths: list[Path]) -> ScanResult:
    """Lista lo que hay en los ZIP o carpetas sin extraer nada."""
    entries, skipped = [], []
    for path in paths:
        if path.is_dir():
            for f in sorted(path.rglob("*")):
                if f.is_file():
                    _add(entries, skipped, path, False, f.relative_to(path).as_posix(), f.stat().st_size)
        elif zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as zf:
                for info in zf.infolist():
                    if not info.is_dir():
                        _add(entries, skipped, path, True, info.filename, info.file_size)
        else:
            raise ValueError(f"No es un ZIP ni una carpeta: {path}")
    return ScanResult(entries, skipped)


def _add(entries: list, skipped: list, container: Path, is_zip: bool, member: str, size: int) -> None:
    safe = safe_inner_path(member)
    if safe is None or is_junk(member):
        skipped.append(member)
        return
    kind = classify(member)
    if kind is None and not is_sidecar(member):
        skipped.append(member)
        return
    entries.append(TakeoutEntry(container, is_zip, safe.as_posix(), member, size, kind))


def check_disk_space(target: Path, needed: int) -> None:
    target.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(target).free
    if needed + DISK_MARGIN > free:
        raise OSError(f"Espacio insuficiente en {target}: hacen falta {_gb(needed)} "
                      f"(+{_gb(DISK_MARGIN)} de margen) y hay {_gb(free)} libres")


def _gb(n: int) -> str:
    return f"{n / 1024 ** 3:.1f} GB"


def ingest(ctx: JobContext, params: dict[str, Any], *, media: MediaRepository,
           staging_root: Path) -> dict[str, Any]:
    """Handler del job ``ingest_takeout``. ``params = {"paths": [ZIP o carpeta, …]}``."""
    paths = [Path(p) for p in params.get("paths", [])]
    if not paths:
        raise ValueError("No se ha indicado ningún ZIP ni carpeta de Takeout")
    for p in paths:
        if not p.exists():
            raise FileNotFoundError(f"No existe: {p}")

    ctx.report(progress=0, message="Leyendo el contenido del Takeout…")
    result = scan(paths)
    staging = staging_root / ctx.job_id[:8]
    if result.bytes_to_extract:
        check_disk_space(staging, result.bytes_to_extract)

    total_bytes = sum(e.size for e in result.entries) or 1
    done_bytes = 0
    # Cada ZIP se extrae en su propia subcarpeta (0, 1, 2…): los Takeout partidos repiten carpetas.
    zip_index = {p: i for i, p in enumerate(p for p in paths if not p.is_dir())}
    counts = {"photos": 0, "videos": 0, "sidecars": 0}
    pending: list[MediaItem] = []

    # 1) Extraer. Las fechas se leen después: un .json puede venir en el ZIP detrás de su foto.
    open_zips: dict[Path, zipfile.ZipFile] = {}
    try:
        for entry in result.entries:
            ctx.check_cancelled()
            if entry.is_zip:
                if entry.container not in open_zips:
                    open_zips[entry.container] = zipfile.ZipFile(entry.container)
                local = staging / str(zip_index[entry.container]) / entry.inner
                done_bytes = _extract(ctx, open_zips[entry.container], entry, local, done_bytes, total_bytes)
            else:
                local = entry.container / entry.inner
                done_bytes += entry.size

            if entry.kind is None:
                counts["sidecars"] += 1
            else:
                pending.append(MediaItem(source=Source.TAKEOUT, source_ref=entry.source_ref,
                                         filename=PurePosixPath(entry.inner).name, kind=entry.kind,
                                         size_bytes=entry.size, local_path=str(local), job_id=ctx.job_id))
                counts["photos" if entry.kind is Kind.PHOTO else "videos"] += 1
            ctx.report(progress=EXTRACT_SHARE * done_bytes / total_bytes,
                       message=f"Extrayendo: {len(pending)} de {len(result.media)} elementos")
    finally:
        for zf in open_zips.values():
            zf.close()

    # 2) Fechas desde los .json (T-105) y alta en la base de datos.
    dates = {s.value: 0 for s in DateSource} | {"undated": 0}
    listings: dict[Path, list[str]] = {}
    for i, item in enumerate(pending, start=1):
        ctx.check_cancelled()
        local = Path(item.local_path)
        if local.parent not in listings:
            listings[local.parent] = [p.name for p in local.parent.iterdir() if p.is_file()]
        taken_at, source = resolve_taken_at(local, listings[local.parent])
        item.taken_at = taken_at.isoformat() if taken_at else None
        dates[source.value if source else "undated"] += 1
        if i % BATCH == 0 or i == len(pending):
            media.upsert_many(pending[i - (i % BATCH or BATCH):i])
            ctx.report(progress=EXTRACT_SHARE + (1 - EXTRACT_SHARE) * i / len(pending),
                       message=f"Leyendo fechas: {i} de {len(pending)}")

    log.info("Takeout ingerido: %s, fechas %s (%d ignorados)", counts, dates, len(result.skipped))
    return {**counts, "items": counts["photos"] + counts["videos"], "skipped": len(result.skipped),
            "bytes": sum(e.size for e in result.media), "dates": dates,
            "staging_dir": str(staging) if result.bytes_to_extract else None}


def _extract(ctx: JobContext, zf: zipfile.ZipFile, entry: TakeoutEntry, dst: Path,
             done_bytes: int, total_bytes: int) -> int:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".part")
    with zf.open(entry.member) as src, open(tmp, "wb") as out:
        while chunk := src.read(CHUNK):
            ctx.check_cancelled()
            out.write(chunk)
            done_bytes += len(chunk)
            if entry.size > 8 * CHUNK:  # progreso dentro de los ficheros grandes (vídeos)
                ctx.report(progress=EXTRACT_SHARE * done_bytes / total_bytes)
    tmp.replace(dst)
    return done_bytes
