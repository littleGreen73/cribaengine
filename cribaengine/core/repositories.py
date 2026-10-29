"""Acceso a datos: un repositorio por entidad, sin SQL fuera de este módulo."""
# Anotaciones diferidas: los métodos ``list`` taparían el ``list`` de Python en el cuerpo de la clase.
from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable
from typing import Any

from cribaengine.core.db import Database
from cribaengine.core.models import (DuplicateGroup, GroupCategory, ItemState, Job, JobStatus, Kind,
                                     MediaItem, Scope, Source, now_iso)

MEDIA_COLUMNS = list(MediaItem.model_fields)
# Columnas que una nueva ingesta del mismo fichero puede actualizar (no toca id, estado ni fecha de alta).
MEDIA_REFRESHABLE = [c for c in MEDIA_COLUMNS
                     if c not in ("id", "source", "source_ref", "state", "already_in_library", "created_at")]
BOOL_COLUMNS = {"is_blurry", "is_screenshot", "already_in_library"}


def _media_from_row(row: sqlite3.Row) -> MediaItem:
    data = dict(row)
    for col in BOOL_COLUMNS:
        if data[col] is not None:
            data[col] = bool(data[col])
    return MediaItem(**data)


def _media_values(item: MediaItem) -> dict[str, Any]:
    data = item.model_dump(mode="json")
    for col in BOOL_COLUMNS:
        if data[col] is not None:
            data[col] = int(data[col])
    return data


class MediaRepository:
    def __init__(self, db: Database):
        self.db = db

    _UPSERT = (f"INSERT INTO media_item ({', '.join(MEDIA_COLUMNS)}) "
               f"VALUES ({', '.join(f':{c}' for c in MEDIA_COLUMNS)}) "
               f"ON CONFLICT (source, source_ref) DO UPDATE SET "
               f"{', '.join(f'{c} = excluded.{c}' for c in MEDIA_REFRESHABLE)}")

    def upsert(self, item: MediaItem) -> MediaItem:
        """Inserta el elemento o, si ya existe el mismo (source, source_ref), refresca sus metadatos."""
        with self.db.connect() as conn:
            row = conn.execute(self._UPSERT + " RETURNING *", _media_values(item)).fetchone()
        return _media_from_row(row)

    def upsert_many(self, items: Iterable[MediaItem]) -> int:
        """Como ``upsert`` para muchos a la vez, en una sola transacción (las ingestas grandes)."""
        rows = [_media_values(i) for i in items]
        if rows:
            with self.db.connect() as conn:
                conn.executemany(self._UPSERT, rows)
        return len(rows)

    def get(self, item_id: str) -> MediaItem | None:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM media_item WHERE id = ?", (item_id,)).fetchone()
        return _media_from_row(row) if row else None

    def list(self, *, source: Source | None = None, kind: Kind | None = None,
             state: ItemState | None = None, job_id: str | None = None,
             limit: int = 500, offset: int = 0) -> list[MediaItem]:
        where, args = self._filters(source=source, kind=kind, state=state, job_id=job_id)
        with self.db.connect() as conn:
            rows = conn.execute(f"SELECT * FROM media_item {where} ORDER BY taken_at, filename "
                                f"LIMIT ? OFFSET ?", (*args, limit, offset)).fetchall()
        return [_media_from_row(r) for r in rows]

    def count(self, **filters: Any) -> int:
        where, args = self._filters(**filters)
        with self.db.connect() as conn:
            return conn.execute(f"SELECT COUNT(*) FROM media_item {where}", args).fetchone()[0]

    def find_by_sha256(self, sha256: str) -> list[MediaItem]:
        with self.db.connect() as conn:
            rows = conn.execute("SELECT * FROM media_item WHERE sha256 = ?", (sha256,)).fetchall()
        return [_media_from_row(r) for r in rows]

    def update_state(self, item_ids: Iterable[str], state: ItemState) -> int:
        ids = list(item_ids)
        if not ids:
            return 0
        with self.db.connect() as conn:
            cur = conn.execute(f"UPDATE media_item SET state = ? WHERE id IN ({', '.join('?' * len(ids))})",
                               (state.value, *ids))
        return cur.rowcount

    @staticmethod
    def _filters(**filters: Any) -> tuple[str, tuple]:
        clauses, args = [], []
        for col, value in filters.items():
            if value is not None:
                clauses.append(f"{col} = ?")
                args.append(value.value if hasattr(value, "value") else value)
        return ("WHERE " + " AND ".join(clauses) if clauses else ""), tuple(args)


class GroupRepository:
    def __init__(self, db: Database):
        self.db = db

    def create(self, category: GroupCategory, scope: Scope, item_ids: list[str],
               recommended_item_id: str | None = None) -> DuplicateGroup:
        if recommended_item_id and recommended_item_id not in item_ids:
            raise ValueError("El elemento recomendado tiene que pertenecer al grupo")
        group = DuplicateGroup(category=category, scope=scope, item_ids=item_ids,
                               recommended_item_id=recommended_item_id)
        with self.db.connect() as conn:
            conn.execute("INSERT INTO duplicate_group (id, category, scope, recommended_item_id, created_at) "
                         "VALUES (?, ?, ?, ?, ?)",
                         (group.id, category.value, scope.value, recommended_item_id, group.created_at))
            conn.executemany("INSERT INTO group_member (group_id, item_id) VALUES (?, ?)",
                             [(group.id, i) for i in item_ids])
        return group

    def get(self, group_id: str) -> DuplicateGroup | None:
        groups = self._select("WHERE g.id = ?", (group_id,))
        return groups[0] if groups else None

    def list(self, scope: Scope, category: GroupCategory | None = None) -> list[DuplicateGroup]:
        if category:
            return self._select("WHERE g.scope = ? AND g.category = ?", (scope.value, category.value))
        return self._select("WHERE g.scope = ?", (scope.value,))

    def delete_scope(self, scope: Scope) -> int:
        """Borra los grupos de un ámbito (antes de volver a analizar). Los elementos no se tocan."""
        with self.db.connect() as conn:
            return conn.execute("DELETE FROM duplicate_group WHERE scope = ?", (scope.value,)).rowcount

    def _select(self, where: str, args: tuple) -> list[DuplicateGroup]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT g.*, (SELECT json_group_array(m.item_id) FROM group_member m "
                "             WHERE m.group_id = g.id) AS item_ids_json "
                f"FROM duplicate_group g {where} ORDER BY g.created_at, g.id", args).fetchall()
        return [DuplicateGroup(**{k: r[k] for k in r.keys() if k != "item_ids_json"},
                               item_ids=sorted(json.loads(r["item_ids_json"])))
                for r in rows]


class JobRepository:
    def __init__(self, db: Database):
        self.db = db

    def create(self, job_type: str, params: dict[str, Any] | None = None) -> Job:
        job = Job(type=job_type, params=params or {})
        with self.db.connect() as conn:
            conn.execute("INSERT INTO job (id, type, status, progress, params_json, created_at) "
                         "VALUES (?, ?, ?, ?, ?, ?)",
                         (job.id, job.type, job.status.value, job.progress, json.dumps(job.params), job.created_at))
        return job

    def get(self, job_id: str) -> Job | None:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM job WHERE id = ?", (job_id,)).fetchone()
        return self._from_row(row) if row else None

    def list(self, limit: int = 50) -> list[Job]:
        with self.db.connect() as conn:
            rows = conn.execute("SELECT * FROM job ORDER BY created_at DESC, rowid DESC LIMIT ?",
                                (limit,)).fetchall()
        return [self._from_row(r) for r in rows]

    def save(self, job: Job) -> None:
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE job SET status = ?, progress = ?, total = ?, message = ?, result_json = ?, "
                "error = ?, started_at = ?, finished_at = ? WHERE id = ?",
                (job.status.value, job.progress, job.total, job.message,
                 json.dumps(job.result) if job.result is not None else None,
                 job.error, job.started_at, job.finished_at, job.id))

    def mark_interrupted(self) -> int:
        """Al arrancar: los jobs que quedaron a medias en una ejecución anterior pasan a FAILED."""
        with self.db.connect() as conn:
            return conn.execute(
                "UPDATE job SET status = 'FAILED', error = 'Interrumpido al cerrarse la app', finished_at = ? "
                "WHERE status IN ('PENDING', 'RUNNING')", (now_iso(),)).rowcount

    @staticmethod
    def _from_row(row: sqlite3.Row) -> Job:
        data = dict(row)
        data["params"] = json.loads(data.pop("params_json") or "{}")
        result = data.pop("result_json")
        data["result"] = json.loads(result) if result else None
        data["status"] = JobStatus(data["status"])
        return Job(**data)


class SettingsRepository:
    def __init__(self, db: Database):
        self.db = db

    def get(self, key: str, default: Any = None) -> Any:
        with self.db.connect() as conn:
            row = conn.execute("SELECT value_json FROM settings WHERE key = ?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def set(self, key: str, value: Any) -> None:
        with self.db.connect() as conn:
            conn.execute("INSERT INTO settings (key, value_json) VALUES (?, ?) "
                         "ON CONFLICT (key) DO UPDATE SET value_json = excluded.value_json",
                         (key, json.dumps(value)))

    def all(self) -> dict[str, Any]:
        with self.db.connect() as conn:
            return {k: json.loads(v) for k, v in conn.execute("SELECT key, value_json FROM settings")}
