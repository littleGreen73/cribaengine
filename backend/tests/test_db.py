import sqlite3

import pytest

from photonlocal.core.db import MIGRATIONS, Database

TABLES = {"job", "media_item", "duplicate_group", "group_member", "import_log",
          "cleanup_history", "tag", "settings"}


@pytest.fixture
def db(tmp_path) -> Database:
    database = Database(tmp_path / "sub" / "photonlocal.db")
    database.migrate()
    return database


def test_migracion_crea_todas_las_tablas(db):
    with db.connect() as conn:
        names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert TABLES <= names
    assert db.version == len(MIGRATIONS)


def test_migrar_dos_veces_no_hace_nada(db):
    assert db.migrate() == len(MIGRATIONS)


def test_claves_foraneas_activas(db):
    with pytest.raises(sqlite3.IntegrityError):
        with db.connect() as conn:
            conn.execute("INSERT INTO group_member (group_id, item_id) VALUES ('no', 'existe')")


def test_rechaza_valores_fuera_del_catalogo(db):
    with pytest.raises(sqlite3.IntegrityError):
        with db.connect() as conn:
            conn.execute("INSERT INTO media_item (id, source, source_ref, filename, kind, created_at) "
                         "VALUES ('1', 'dropbox', 'x', 'a.jpg', 'photo', 'now')")


def test_rollback_si_falla_la_transaccion(db):
    with pytest.raises(RuntimeError):
        with db.connect() as conn:
            conn.execute("INSERT INTO settings (key, value_json) VALUES ('a', '1')")
            raise RuntimeError
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM settings").fetchone()[0] == 0


def test_no_abre_una_base_de_datos_mas_nueva(db):
    with db.connect() as conn:
        conn.execute(f"PRAGMA user_version = {len(MIGRATIONS) + 1}")
    with pytest.raises(RuntimeError, match="más nueva"):
        db.migrate()


def test_la_app_migra_al_arrancar(client, settings):
    assert settings.db_path.exists()
    assert Database(settings.db_path).version == len(MIGRATIONS)
