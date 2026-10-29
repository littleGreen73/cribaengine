"""Modelos del dominio (TEC-01 §1.4). Se usan tanto en los repositorios como en la API."""
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field


def new_id() -> str:
    return uuid4().hex


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Source(StrEnum):
    DRIVE = "drive"
    TAKEOUT = "takeout"
    PHOTOS = "photos"


class Kind(StrEnum):
    PHOTO = "photo"
    VIDEO = "video"


class ItemState(StrEnum):
    PENDING = "PENDING"
    KEPT = "KEPT"
    APPROVED = "APPROVED"
    DISCARDED = "DISCARDED"
    SELECTED_FOR_DELETION = "SELECTED_FOR_DELETION"
    DELETED = "DELETED"
    IMPORTED = "IMPORTED"


class GroupCategory(StrEnum):
    EXACT_DUPLICATE = "EXACT_DUPLICATE"
    SIMILAR_BURST = "SIMILAR_BURST"
    BLURRY_OR_GARBAGE = "BLURRY_OR_GARBAGE"
    HEAVY_VIDEO = "HEAVY_VIDEO"
    CROSS_DUPLICATE = "CROSS_DUPLICATE"


class Scope(StrEnum):
    MIGRATION = "migration"
    LIBRARY = "library"


class JobStatus(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    DONE = "DONE"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"

    @property
    def finished(self) -> bool:
        return self in (JobStatus.DONE, JobStatus.FAILED, JobStatus.CANCELLED)


class MediaItem(BaseModel):
    id: str = Field(default_factory=new_id)
    source: Source
    source_ref: str  # id de Drive, ruta dentro del Takeout o uuid de Fotos
    filename: str
    kind: Kind
    size_bytes: int | None = None
    width: int | None = None
    height: int | None = None
    duration: float | None = None
    taken_at: str | None = None  # ISO-8601 UTC
    sha256: str | None = None
    md5: str | None = None
    phash: str | None = None
    blur_score: float | None = None
    is_blurry: bool | None = None
    is_screenshot: bool | None = None
    local_path: str | None = None
    state: ItemState = ItemState.PENDING
    already_in_library: bool = False
    job_id: str | None = None
    created_at: str = Field(default_factory=now_iso)


class DuplicateGroup(BaseModel):
    id: str = Field(default_factory=new_id)
    category: GroupCategory
    scope: Scope
    recommended_item_id: str | None = None
    item_ids: list[str] = []
    created_at: str = Field(default_factory=now_iso)


class Job(BaseModel):
    id: str = Field(default_factory=new_id)
    type: str
    status: JobStatus = JobStatus.PENDING
    progress: float = 0.0  # 0.0 – 1.0
    total: int | None = None
    message: str | None = None
    params: dict[str, Any] = {}
    result: dict[str, Any] | None = None
    error: str | None = None
    created_at: str = Field(default_factory=now_iso)
    started_at: str | None = None
    finished_at: str | None = None
