"""Origen Google Drive (RF-02, RF-03): cuota, carpetas y fotos/vídeos **sin descargar nada**.

Se usa la API REST de Drive v3 directamente con la sesión autorizada de ``google-auth``: hacen
falta tres llamadas (``about``, ``files.list`` y, en T-108, ``files.get``) y así no se añade el
cliente completo de Google. Los errores temporales (429, 5xx, límites de ritmo) se reintentan con
espera exponencial.

Cada foto o vídeo se registra como ``MediaItem`` con ``source = drive``, ``source_ref`` = id de
Drive y el ``md5Checksum`` que da Drive, que sirve para los duplicados exactos (T-109) sin bajar
el fichero. ``local_path`` queda vacío hasta que T-108 descargue miniatura u original.
"""
from __future__ import annotations

import logging
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

from photonlocal.core.jobs import JobContext
from photonlocal.core.models import Kind, MediaItem, Source
from photonlocal.core.repositories import MediaRepository

log = logging.getLogger(__name__)

API = "https://www.googleapis.com/drive/v3"
FOLDER_MIME = "application/vnd.google-apps.folder"
FILE_FIELDS = ("id,name,mimeType,size,md5Checksum,createdTime,parents,"
               "imageMediaMetadata(width,height,time),videoMediaMetadata(width,height,durationMillis)")
PAGE_SIZE = 1000
RETRY_STATUS = {429, 500, 502, 503, 504}
RETRY_REASONS = {"rateLimitExceeded", "userRateLimitExceeded", "backendError"}
MAX_ATTEMPTS = 5
BATCH = 500  # elementos guardados por transacción


class HttpSession(Protocol):
    def get(self, url: str, params: dict | None = None, timeout: float | None = None) -> Any: ...


class DriveError(Exception):
    pass


@dataclass(frozen=True)
class Quota:
    usage: int                 # bytes usados en toda la cuenta (Drive + Gmail + Fotos)
    usage_in_drive: int
    usage_in_trash: int
    limit: int | None          # None = sin límite (cuentas de empresa)


@dataclass(frozen=True)
class Folder:
    id: str
    name: str


class DriveClient:
    def __init__(self, session: HttpSession, sleep: Callable[[float], None] = time.sleep):
        self.session = session
        self.sleep = sleep

    def _get(self, path: str, params: dict | None = None) -> dict:
        for attempt in range(1, MAX_ATTEMPTS + 1):
            response = self.session.get(f"{API}/{path}", params=params, timeout=30)
            if response.status_code == 200:
                return response.json()
            if attempt < MAX_ATTEMPTS and self._retryable(response):
                wait = 2 ** (attempt - 1)
                log.info("Drive %s respondió %s; reintento en %ss", path, response.status_code, wait)
                self.sleep(wait)
                continue
            raise DriveError(f"Drive {path}: HTTP {response.status_code} {self._reason(response) or ''}".strip())
        raise AssertionError("inalcanzable")

    @staticmethod
    def _reason(response: Any) -> str | None:
        try:
            errors = response.json().get("error", {}).get("errors", [])
            return errors[0].get("reason") if errors else None
        except ValueError:
            return None

    def _retryable(self, response: Any) -> bool:
        return response.status_code in RETRY_STATUS or (
            response.status_code == 403 and self._reason(response) in RETRY_REASONS)

    def _pages(self, params: dict) -> Iterator[dict]:
        token = None
        while True:
            page = self._get("files", {**params, **({"pageToken": token} if token else {})})
            yield from page.get("files", [])
            token = page.get("nextPageToken")
            if not token:
                return

    # --- consultas -----------------------------------------------------------------

    def quota(self) -> Quota:
        q = self._get("about", {"fields": "storageQuota"})["storageQuota"]
        return Quota(usage=int(q.get("usage", 0)), usage_in_drive=int(q.get("usageInDrive", 0)),
                     usage_in_trash=int(q.get("usageInDriveTrash", 0)),
                     limit=int(q["limit"]) if q.get("limit") else None)

    def folders(self, parent: str = "root") -> list[Folder]:
        params = {"q": f"'{_quote(parent)}' in parents and mimeType = '{FOLDER_MIME}' and trashed = false",
                  "fields": "nextPageToken,files(id,name)", "orderBy": "name", "pageSize": PAGE_SIZE}
        return [Folder(f["id"], f["name"]) for f in self._pages(params)]

    def media_in(self, folder_id: str) -> Iterator[dict]:
        """Fotos y vídeos que cuelgan directamente de una carpeta (sin bajar a subcarpetas)."""
        params = {"q": f"'{_quote(folder_id)}' in parents and trashed = false and "
                       "(mimeType contains 'image/' or mimeType contains 'video/')",
                  "fields": f"nextPageToken,files({FILE_FIELDS})", "pageSize": PAGE_SIZE}
        return self._pages(params)


def _quote(value: str) -> str:
    return value.replace("\\", "\\\\").replace("'", "\\'")


# --- de fichero de Drive a MediaItem ---------------------------------------------------

def _exif_time(value: str | None) -> datetime | None:
    """``imageMediaMetadata.time`` viene como EXIF ("2019:06:24 11:00:00"), en hora local."""
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y:%m:%d %H:%M:%S").replace(tzinfo=UTC)
    except ValueError:
        return None


def to_media_item(f: dict, job_id: str | None = None) -> MediaItem | None:
    mime = f.get("mimeType", "")
    kind = Kind.PHOTO if mime.startswith("image/") else Kind.VIDEO if mime.startswith("video/") else None
    if kind is None:
        return None
    image, video = f.get("imageMediaMetadata") or {}, f.get("videoMediaMetadata") or {}
    taken = _exif_time(image.get("time"))
    if taken is None and f.get("createdTime"):
        taken = datetime.fromisoformat(f["createdTime"].replace("Z", "+00:00"))
    return MediaItem(source=Source.DRIVE, source_ref=f["id"], filename=f.get("name", f["id"]), kind=kind,
                     size_bytes=int(f["size"]) if f.get("size") else None,
                     width=image.get("width") or video.get("width"),
                     height=image.get("height") or video.get("height"),
                     duration=int(video["durationMillis"]) / 1000 if video.get("durationMillis") else None,
                     taken_at=taken.isoformat(timespec="seconds") if taken else None,
                     md5=f.get("md5Checksum"), job_id=job_id)


# --- job de ingesta --------------------------------------------------------------------

def ingest(ctx: JobContext, params: dict[str, Any], *, media: MediaRepository,
           client_factory: Callable[[], DriveClient]) -> dict[str, Any]:
    """Handler del job ``ingest_drive``. ``params = {"folder_ids": [...], "recursive": true}``."""
    folder_ids: list[str] = params.get("folder_ids") or ["root"]
    recursive = bool(params.get("recursive", True))
    client = client_factory()

    pending, seen = list(folder_ids), set()
    counts = {"photos": 0, "videos": 0, "folders": 0, "bytes": 0}
    while pending:
        ctx.check_cancelled()
        folder = pending.pop(0)
        if folder in seen:
            continue
        seen.add(folder)
        counts["folders"] += 1
        batch: list[MediaItem] = []
        for f in client.media_in(folder):
            ctx.check_cancelled()
            item = to_media_item(f, ctx.job_id)
            if item is None:
                continue
            batch.append(item)
            counts["photos" if item.kind is Kind.PHOTO else "videos"] += 1
            counts["bytes"] += item.size_bytes or 0
            if len(batch) >= BATCH:
                media.upsert_many(batch)
                batch.clear()
        media.upsert_many(batch)
        if recursive:
            pending.extend(sub.id for sub in client.folders(folder))
        found = counts["photos"] + counts["videos"]
        # El total de carpetas no se conoce de antemano: el progreso se acerca a 1 sin llegar.
        ctx.report(progress=len(seen) / (len(seen) + len(pending) + 1),
                   message=f"{found} fotos y vídeos en {counts['folders']} carpetas")
    log.info("Drive listado: %s", counts)
    return {**counts, "items": counts["photos"] + counts["videos"]}
