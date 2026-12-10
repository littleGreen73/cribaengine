"""Base de datos SQLite (ADR-03) y migraciones.

Cada operación abre su propia conexión (SQLite lo hace barato), así la API y los jobs en
segundo plano pueden usar la base de datos desde hilos distintos sin compartir conexiones.
La versión del esquema se guarda en ``PRAGMA user_version``.
"""
import logging
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

log = logging.getLogger(__name__)

# Cada entrada es una migración; nunca se edita una ya publicada: se añade otra al final.
MIGRATIONS: list[str] = [
    # 1 · Esquema inicial (TEC-01 §1.4)
    """
    CREATE TABLE job (
        id          TEXT PRIMARY KEY,
        type        TEXT NOT NULL,
        status      TEXT NOT NULL CHECK (status IN ('PENDING','RUNNING','DONE','FAILED','CANCELLED')),
        progress    REAL NOT NULL DEFAULT 0,
        total       INTEGER,
        message     TEXT,
        params_json TEXT NOT NULL DEFAULT '{}',
        result_json TEXT,
        error       TEXT,
        created_at  TEXT NOT NULL,
        started_at  TEXT,
        finished_at TEXT
    );

    CREATE TABLE media_item (
        id                 TEXT PRIMARY KEY,
        source             TEXT NOT NULL CHECK (source IN ('drive','takeout','photos')),
        source_ref         TEXT NOT NULL,
        filename           TEXT NOT NULL,
        kind               TEXT NOT NULL CHECK (kind IN ('photo','video')),
        size_bytes         INTEGER,
        width              INTEGER,
        height             INTEGER,
        duration           REAL,
        taken_at           TEXT,
        sha256             TEXT,
        md5                TEXT,
        phash              TEXT,
        blur_score         REAL,
        is_blurry          INTEGER,
        is_screenshot      INTEGER,
        local_path         TEXT,
        state              TEXT NOT NULL DEFAULT 'PENDING' CHECK (state IN
                           ('PENDING','KEPT','APPROVED','DISCARDED','SELECTED_FOR_DELETION','DELETED','IMPORTED')),
        already_in_library INTEGER NOT NULL DEFAULT 0,
        job_id             TEXT REFERENCES job(id) ON DELETE SET NULL,
        created_at         TEXT NOT NULL,
        UNIQUE (source, source_ref)
    );
    CREATE INDEX ix_media_sha256 ON media_item(sha256);
    CREATE INDEX ix_media_md5 ON media_item(md5);
    CREATE INDEX ix_media_taken_at ON media_item(taken_at);
    CREATE INDEX ix_media_state ON media_item(state);

    CREATE TABLE duplicate_group (
        id                  TEXT PRIMARY KEY,
        category            TEXT NOT NULL CHECK (category IN
                            ('EXACT_DUPLICATE','SIMILAR_BURST','BLURRY_OR_GARBAGE','HEAVY_VIDEO','CROSS_DUPLICATE')),
        scope               TEXT NOT NULL CHECK (scope IN ('migration','library')),
        recommended_item_id TEXT REFERENCES media_item(id) ON DELETE SET NULL,
        created_at          TEXT NOT NULL
    );
    CREATE INDEX ix_group_scope ON duplicate_group(scope, category);

    CREATE TABLE group_member (
        group_id TEXT NOT NULL REFERENCES duplicate_group(id) ON DELETE CASCADE,
        item_id  TEXT NOT NULL REFERENCES media_item(id) ON DELETE CASCADE,
        PRIMARY KEY (group_id, item_id)
    );
    CREATE INDEX ix_member_item ON group_member(item_id);

    CREATE TABLE import_log (
        item_id     TEXT PRIMARY KEY REFERENCES media_item(id) ON DELETE CASCADE,
        photos_uuid TEXT,
        album       TEXT,
        imported_at TEXT NOT NULL
    );

    CREATE TABLE cleanup_history (
        id          TEXT PRIMARY KEY,
        at          TEXT NOT NULL,
        action      TEXT NOT NULL,
        items       INTEGER NOT NULL,
        bytes_freed INTEGER NOT NULL DEFAULT 0,
        origin      TEXT
    );

    CREATE TABLE tag (
        item_id     TEXT PRIMARY KEY REFERENCES media_item(id) ON DELETE CASCADE,
        type        TEXT,
        description TEXT,
        is_garbage  INTEGER,
        model       TEXT
    );

    CREATE TABLE settings (
        key        TEXT PRIMARY KEY,
        value_json TEXT NOT NULL
    );
    """,
    # 2 · Tablas en español (TEC-01 de Criba, ADR-C09) y sesiones de la PWA (ADR-C03).
    # Las columnas siguen como estaban. RENAME actualiza las claves foráneas de las demás tablas.
    """
    ALTER TABLE job RENAME TO trabajos;
    ALTER TABLE media_item RENAME TO items;
    ALTER TABLE duplicate_group RENAME TO grupos;
    ALTER TABLE group_member RENAME TO grupo_miembros;
    ALTER TABLE import_log RENAME TO registro_importacion;
    ALTER TABLE cleanup_history RENAME TO historial;
    ALTER TABLE tag RENAME TO etiquetas;
    ALTER TABLE settings RENAME TO ajustes;

    -- Sesiones de la PWA: solo el hash del valor de la cookie, nunca el valor.
    CREATE TABLE sesiones (
        hash        TEXT PRIMARY KEY,
        creada_en   TEXT NOT NULL,
        caduca_en   TEXT NOT NULL,
        ultimo_uso  TEXT
    );
    CREATE INDEX ix_sesiones_caduca ON sesiones(caduca_en);
    """,
]


class Database:
    def __init__(self, path: Path):
        self.path = Path(path)

    def _open(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 30000")
        return conn

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        """Conexión en una transacción: commit al salir, rollback si hay excepción."""
        conn = self._open()
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    @property
    def version(self) -> int:
        with self.connect() as conn:
            return conn.execute("PRAGMA user_version").fetchone()[0]

    def migrate(self) -> int:
        """Aplica las migraciones pendientes y devuelve la versión final del esquema."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = self._open()
        try:
            conn.execute("PRAGMA journal_mode = WAL")
            current = conn.execute("PRAGMA user_version").fetchone()[0]
            if current > len(MIGRATIONS):
                raise RuntimeError(f"La base de datos es de una versión más nueva ({current}) que esta app")
            for number, script in enumerate(MIGRATIONS[current:], start=current + 1):
                # executescript hace COMMIT implícito: BEGIN y user_version van dentro del script
                conn.executescript(f"BEGIN;\n{script}\nPRAGMA user_version = {number};\nCOMMIT;")
                log.info("Migración %d aplicada", number)
            return conn.execute("PRAGMA user_version").fetchone()[0]
        except Exception:
            if conn.in_transaction:
                conn.rollback()
            raise
        finally:
            conn.close()
