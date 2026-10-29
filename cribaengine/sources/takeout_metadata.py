"""Metadatos de Google Takeout (RF-04): la fecha real de cada foto sale de su ``.json``.

Google nombra los ``.json`` de varias formas, y este módulo las cubre todas:

* ``IMG_0001.jpg.json``                           (formato clásico)
* ``IMG_0001.jpg.supplemental-metadata.json``     (desde 2024)
* ``IMG_20240101_123456789_HDR.jpg.supplemental-metad.json``  (nombre recortado si es largo)
* ``IMG_0001(1).jpg`` → ``IMG_0001.jpg(1).json``  (el contador pasa detrás de la extensión)
* ``IMG_0001-editado.jpg`` → usa el ``.json`` del original ``IMG_0001.jpg``
* ``IMG_0001.MP4`` de una Live Photo → usa el ``.json`` de ``IMG_0001.HEIC``

Orden para la fecha: ``photoTakenTime`` del ``.json`` → fecha en el nombre del fichero
(``IMG_20240101_123456``, ``PXL_…``, ``2024-01-01 12.34.56``, WhatsApp…) → ``creationTime``
del ``.json`` (fecha de subida a Google, la menos fiable).
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

log = logging.getLogger(__name__)

SUPPLEMENTAL = ".supplemental-metadata"
# Sufijos que añade Google a las fotos editadas, según el idioma de la cuenta.
EDITED_SUFFIXES = ("-editado", "-edited", "-bearbeitet", "-modifié", "-modificato", "-bewerkt", "-editada")
# Recorte mínimo que se acepta como "nombre truncado" para no emparejar por prefijos cortos.
MIN_TRUNCATED = 30
COUNTER_RE = re.compile(r"^(?P<base>.*?)\((?P<n>\d+)\)$")


class DateSource(StrEnum):
    PHOTO_TAKEN = "photo_taken_time"
    FILENAME = "filename"
    CREATION = "creation_time"


@dataclass(frozen=True)
class TakeoutMetadata:
    taken_at: datetime | None = None
    created_at: datetime | None = None
    title: str | None = None
    latitude: float | None = None
    longitude: float | None = None


# --- emparejado foto ↔ .json ------------------------------------------------------

def split_counter(name: str) -> tuple[str, int]:
    """``IMG_0001(1).jpg`` → (``IMG_0001.jpg``, 1). Sin contador → (name, 0)."""
    stem, dot, ext = name.rpartition(".")
    if not dot:
        stem, ext = name, ""
    m = COUNTER_RE.match(stem)
    if not m:
        return name, 0
    return f"{m['base']}.{ext}" if ext else m["base"], int(m["n"])


def strip_edited(name: str) -> str:
    stem, dot, ext = name.rpartition(".")
    for suffix in EDITED_SUFFIXES:
        if stem.lower().endswith(suffix):
            return f"{stem[: -len(suffix)]}{dot}{ext}"
    return name


def _sidecar_matches(json_name: str, media_name: str, counter: int) -> bool:
    """¿Es ``json_name`` el ``.json`` de ``media_name`` (sin contador) con ese contador?"""
    if not json_name.lower().endswith(".json"):
        return False
    stem = json_name[:-5]
    m = COUNTER_RE.match(stem)
    stem, json_counter = (m["base"], int(m["n"])) if m else (stem, 0)
    if json_counter != counter:
        return False
    for full in (media_name + SUPPLEMENTAL, media_name):
        if stem == full:
            return True
        # nombre recortado por Google: prefijo largo del nombre completo
        if len(stem) < len(full) and full.startswith(stem) and \
                (len(stem) >= MIN_TRUNCATED or stem.startswith(media_name + ".")):
            return True
    return False


def find_sidecar(media_path: Path, siblings: list[str] | None = None) -> Path | None:
    """Busca el ``.json`` de una foto o vídeo en su misma carpeta."""
    folder = media_path.parent
    names = siblings if siblings is not None else [p.name for p in folder.iterdir() if p.is_file()]
    jsons = [n for n in names if n.lower().endswith(".json")]

    base, counter = split_counter(media_path.name)
    candidates = [base]
    original = strip_edited(base)
    if original != base:
        candidates.append(original)
    for candidate in candidates:
        for j in jsons:
            if _sidecar_matches(j, candidate, counter):
                return folder / j

    # Live Photo: el vídeo usa el .json de la foto con el mismo nombre base
    stem = Path(base).stem.lower()
    for other in names:
        if other != media_path.name and Path(other).stem.lower() == stem and not other.lower().endswith(".json"):
            for j in jsons:
                if _sidecar_matches(j, other, counter):
                    return folder / j
    return None


# --- lectura del .json y del nombre ------------------------------------------------

def _epoch(block: object) -> datetime | None:
    try:
        ts = int(block["timestamp"])  # type: ignore[index]
    except (KeyError, TypeError, ValueError):
        return None
    return datetime.fromtimestamp(ts, UTC) if ts > 0 else None


def parse_sidecar(path: Path) -> TakeoutMetadata:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        log.warning("No se puede leer %s: %s", path, exc)
        return TakeoutMetadata()
    if not isinstance(data, dict):
        return TakeoutMetadata()
    geo = data.get("geoDataExif") or data.get("geoData") or {}
    lat, lon = geo.get("latitude"), geo.get("longitude")
    has_geo = isinstance(lat, (int, float)) and isinstance(lon, (int, float)) and (lat, lon) != (0, 0)
    return TakeoutMetadata(taken_at=_epoch(data.get("photoTakenTime")),
                           created_at=_epoch(data.get("creationTime")),
                           title=data.get("title"),
                           latitude=lat if has_geo else None,
                           longitude=lon if has_geo else None)


FILENAME_PATTERNS = [
    # IMG_20240101_123456, VID_…, PXL_20240101_123456789, Screenshot_20240101-123456, 20240101_123456
    re.compile(r"(?<!\d)(?P<Y>(?:19|20)\d{2})(?P<m>\d{2})(?P<d>\d{2})[_-](?P<H>\d{2})(?P<M>\d{2})(?P<S>\d{2})"),
    # 2024-01-01 12.34.56 / 2024-01-01_12-34-56
    re.compile(r"(?P<Y>(?:19|20)\d{2})-(?P<m>\d{2})-(?P<d>\d{2})[ _](?P<H>\d{2})[.\-:](?P<M>\d{2})[.\-:](?P<S>\d{2})"),
    # WhatsApp: IMG-20240101-WA0001 (solo día)
    re.compile(r"(?P<Y>(?:19|20)\d{2})(?P<m>\d{2})(?P<d>\d{2})-WA\d+"),
]


def date_from_filename(name: str) -> datetime | None:
    """Fecha y hora escritas en el nombre. Es hora local del móvil: se guarda tal cual, como UTC."""
    for pattern in FILENAME_PATTERNS:
        m = pattern.search(name)
        if m:
            parts = m.groupdict()
            try:
                return datetime(int(parts["Y"]), int(parts["m"]), int(parts["d"]),
                                int(parts.get("H") or 0), int(parts.get("M") or 0), int(parts.get("S") or 0),
                                tzinfo=UTC)
            except ValueError:
                continue
    return None


def resolve_taken_at(media_path: Path, siblings: list[str] | None = None) -> tuple[datetime | None, DateSource | None]:
    """Fecha de la foto y de dónde sale, siguiendo el orden del docstring del módulo."""
    sidecar = find_sidecar(media_path, siblings)
    meta = parse_sidecar(sidecar) if sidecar else TakeoutMetadata()
    if meta.taken_at:
        return meta.taken_at, DateSource.PHOTO_TAKEN
    from_name = date_from_filename(media_path.name)
    if from_name:
        return from_name, DateSource.FILENAME
    if meta.created_at:
        return meta.created_at, DateSource.CREATION
    return None, None
