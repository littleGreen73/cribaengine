import sqlite3

import pytest

from cribaengine.core.db import MIGRATIONS, Database

TABLES = {"trabajos", "items", "grupos", "grupo_miembros", "registro_importacion",
          "historial", "etiquetas", "ajustes", "sesiones"}


@pytest.fixture
def db(tmp_path) -> Database:
    database = Database(tmp_path / "sub" / "criba.db")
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
            conn.execute("INSERT INTO grupo_miembros (group_id, item_id) VALUES ('no', 'existe')")


def test_rechaza_valores_fuera_del_catalogo(db):
    with pytest.raises(sqlite3.IntegrityError):
        with db.connect() as conn:
            conn.execute("INSERT INTO items (id, source, source_ref, filename, kind, created_at) "
                         "VALUES ('1', 'dropbox', 'x', 'a.jpg', 'photo', 'now')")


def test_rollback_si_falla_la_transaccion(db):
    with pytest.raises(RuntimeError):
        with db.connect() as conn:
            conn.execute("INSERT INTO ajustes (key, value_json) VALUES ('a', '1')")
            raise RuntimeError
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM ajustes").fetchone()[0] == 0


def test_no_abre_una_base_de_datos_mas_nueva(db):
    with db.connect() as conn:
        conn.execute(f"PRAGMA user_version = {len(MIGRATIONS) + 1}")
    with pytest.raises(RuntimeError, match="más nueva"):
        db.migrate()


def test_la_app_migra_al_arrancar(client, settings):
    assert settings.db_path.exists()
    assert Database(settings.db_path).version == len(MIGRATIONS)


def test_no_quedan_tablas_con_nombre_en_ingles(db):
    with db.connect() as conn:
        names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert not names & {"job", "media_item", "duplicate_group", "group_member", "import_log",
                        "cleanup_history", "tag", "settings"}


def test_migrar_de_la_version_1_no_pierde_filas(tmp_path):
    """T-005 · Hecho cuando: una base de datos de la versión anterior migra sin perder filas."""
    import sqlite3 as _sqlite3

    ruta = tmp_path / "v1.db"
    conn = _sqlite3.connect(ruta)
    conn.executescript(f"BEGIN;\n{MIGRATIONS[0]}\nPRAGMA user_version = 1;\nCOMMIT;")
    conn.executescript("""
        INSERT INTO job (id, type, status, created_at) VALUES ('j1', 'selftest', 'DONE', 'ahora');
        INSERT INTO media_item (id, source, source_ref, filename, kind, created_at, job_id)
            VALUES ('m1', 'takeout', 'a/b.jpg', 'b.jpg', 'photo', 'ahora', 'j1'),
                   ('m2', 'drive', 'x', 'c.jpg', 'photo', 'ahora', NULL);
        INSERT INTO duplicate_group (id, category, scope, recommended_item_id, created_at)
            VALUES ('g1', 'EXACT_DUPLICATE', 'migration', 'm1', 'ahora');
        INSERT INTO group_member (group_id, item_id) VALUES ('g1', 'm1'), ('g1', 'm2');
        INSERT INTO settings (key, value_json) VALUES ('google', '{}');
        INSERT INTO tag (item_id, type) VALUES ('m1', 'foto');
    """)
    conn.close()

    db = Database(ruta)
    assert db.migrate() == len(MIGRATIONS)
    with db.connect() as c:
        def cuenta(tabla):
            return c.execute(f"SELECT COUNT(*) FROM {tabla}").fetchone()[0]

        assert (cuenta("trabajos"), cuenta("items"), cuenta("grupos"), cuenta("grupo_miembros"),
                cuenta("ajustes"), cuenta("etiquetas")) == (1, 2, 1, 2, 1, 1)
        # Las claves foráneas apuntan ya a las tablas nuevas
        fk = {r["table"] for r in c.execute("PRAGMA foreign_key_list(grupo_miembros)")}
        assert fk == {"grupos", "items"}
        assert c.execute("PRAGMA foreign_key_check").fetchall() == []
