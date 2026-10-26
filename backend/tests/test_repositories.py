"""T-102 · Hecho cuando: tests de creación y consulta de ``media_item`` y grupos."""
import pytest

from photonlocal.core.db import Database
from photonlocal.core.models import (GroupCategory, ItemState, JobStatus, Kind, MediaItem, Scope,
                                     Source)
from photonlocal.core.repositories import (GroupRepository, JobRepository, MediaRepository,
                                           SettingsRepository)


@pytest.fixture
def db(tmp_path) -> Database:
    database = Database(tmp_path / "photonlocal.db")
    database.migrate()
    return database


@pytest.fixture
def media(db):
    return MediaRepository(db)


def photo(ref: str, **kw) -> MediaItem:
    return MediaItem(source=Source.TAKEOUT, source_ref=ref, filename=f"{ref}.jpg", kind=Kind.PHOTO, **kw)


# --- media_item ---------------------------------------------------------------

def test_crear_y_consultar_media_item(media):
    item = media.upsert(photo("IMG_1", width=4032, height=3024, sha256="abc", is_blurry=False,
                              taken_at="2024-07-01T10:00:00+00:00"))
    stored = media.get(item.id)
    assert stored == item
    assert stored.is_blurry is False and stored.state is ItemState.PENDING


def test_upsert_refresca_metadatos_sin_cambiar_id_ni_estado(media):
    first = media.upsert(photo("IMG_1", size_bytes=100))
    media.update_state([first.id], ItemState.APPROVED)
    again = media.upsert(photo("IMG_1", size_bytes=200))
    assert again.id == first.id
    assert again.size_bytes == 200
    assert again.state is ItemState.APPROVED
    assert media.count() == 1


def test_upsert_many_en_una_transaccion(media):
    first = media.upsert(photo("P0", size_bytes=1))
    media.update_state([first.id], ItemState.APPROVED)
    assert media.upsert_many([photo(f"P{i}", size_bytes=2) for i in range(1000)]) == 1000
    assert media.count() == 1000
    again = media.get(first.id)
    assert again.size_bytes == 2 and again.state is ItemState.APPROVED  # refresca sin perder el estado
    assert media.upsert_many([]) == 0


def test_mismo_ref_en_otro_origen_es_otro_elemento(media):
    media.upsert(photo("IMG_1"))
    media.upsert(MediaItem(source=Source.DRIVE, source_ref="IMG_1", filename="IMG_1.jpg", kind=Kind.PHOTO))
    assert media.count() == 2


def test_listar_con_filtros_y_paginacion(media):
    for i in range(5):
        media.upsert(photo(f"P{i}", taken_at=f"2024-01-0{i + 1}T00:00:00+00:00"))
    media.upsert(MediaItem(source=Source.TAKEOUT, source_ref="V1", filename="V1.mov", kind=Kind.VIDEO))
    assert media.count(kind=Kind.VIDEO) == 1
    assert [m.source_ref for m in media.list(kind=Kind.PHOTO, limit=2, offset=1)] == ["P1", "P2"]


def test_buscar_por_sha256(media):
    a = media.upsert(photo("A", sha256="mismo"))
    b = media.upsert(photo("B", sha256="mismo"))
    media.upsert(photo("C", sha256="otro"))
    assert {m.id for m in media.find_by_sha256("mismo")} == {a.id, b.id}


def test_cambiar_estado_en_bloque(media):
    ids = [media.upsert(photo(f"P{i}")).id for i in range(3)]
    assert media.update_state(ids[:2], ItemState.DISCARDED) == 2
    assert media.count(state=ItemState.DISCARDED) == 2
    assert media.update_state([], ItemState.KEPT) == 0


# --- grupos -------------------------------------------------------------------

def test_crear_y_consultar_grupo(db, media):
    a, b = media.upsert(photo("A")), media.upsert(photo("B"))
    groups = GroupRepository(db)
    g = groups.create(GroupCategory.EXACT_DUPLICATE, Scope.MIGRATION, [a.id, b.id], recommended_item_id=a.id)
    stored = groups.get(g.id)
    assert stored.category is GroupCategory.EXACT_DUPLICATE
    assert stored.item_ids == sorted([a.id, b.id])
    assert stored.recommended_item_id == a.id


def test_listar_grupos_por_ambito_y_categoria(db, media):
    a, b, c = (media.upsert(photo(x)) for x in "ABC")
    groups = GroupRepository(db)
    groups.create(GroupCategory.EXACT_DUPLICATE, Scope.MIGRATION, [a.id, b.id])
    groups.create(GroupCategory.SIMILAR_BURST, Scope.MIGRATION, [b.id, c.id])
    groups.create(GroupCategory.EXACT_DUPLICATE, Scope.LIBRARY, [a.id, c.id])
    assert len(groups.list(Scope.MIGRATION)) == 2
    assert len(groups.list(Scope.MIGRATION, GroupCategory.SIMILAR_BURST)) == 1
    assert groups.delete_scope(Scope.MIGRATION) == 2
    assert groups.list(Scope.MIGRATION) == [] and len(groups.list(Scope.LIBRARY)) == 1
    assert media.count() == 3  # borrar grupos no borra elementos


def test_recomendado_debe_ser_del_grupo(db, media):
    a = media.upsert(photo("A"))
    with pytest.raises(ValueError):
        GroupRepository(db).create(GroupCategory.EXACT_DUPLICATE, Scope.MIGRATION, [a.id], "otro")


def test_grupo_con_elemento_inexistente_falla_entero(db):
    groups = GroupRepository(db)
    with pytest.raises(Exception):
        groups.create(GroupCategory.EXACT_DUPLICATE, Scope.MIGRATION, ["no-existe"])
    assert groups.list(Scope.MIGRATION) == []


# --- jobs y ajustes -------------------------------------------------------------

def test_job_crear_guardar_y_recuperar(db):
    jobs = JobRepository(db)
    job = jobs.create("ingest", {"zip": "takeout.zip"})
    job.status, job.progress, job.result = JobStatus.DONE, 1.0, {"items": 3}
    jobs.save(job)
    stored = jobs.get(job.id)
    assert stored.status is JobStatus.DONE and stored.params == {"zip": "takeout.zip"}
    assert stored.result == {"items": 3}


def test_jobs_interrumpidos_pasan_a_failed(db):
    jobs = JobRepository(db)
    running = jobs.create("analyze")
    running.status = JobStatus.RUNNING
    jobs.save(running)
    assert jobs.mark_interrupted() == 1
    assert jobs.get(running.id).status is JobStatus.FAILED


def test_ajustes_json(db):
    s = SettingsRepository(db)
    assert s.get("blur_threshold", 100) == 100
    s.set("blur_threshold", 80)
    s.set("ollama", {"vision": "qwen3-vl:8b"})
    assert s.get("blur_threshold") == 80
    assert s.all() == {"blur_threshold": 80, "ollama": {"vision": "qwen3-vl:8b"}}
