"""T-104 · TakeoutSource. Hecho cuando: un ZIP grande se extrae sin cargarlo en memoria."""
import json
import tracemalloc
import zipfile
from pathlib import Path

import pytest

from cribaengine.core.db import Database
from cribaengine.core.jobs import JobCancelled
from cribaengine.core.models import Kind, Source
from cribaengine.core.repositories import MediaRepository
from cribaengine.sources import takeout

ALBUM = "Takeout/Google Fotos/Viaje Aranda 2024"


JOB_ID = "abcdef1234567890"


class FakeCtx:
    """Contexto de job mínimo para llamar al handler sin el JobManager."""

    def __init__(self, cancel_after_reports: int | None = None):
        self.job_id = JOB_ID  # el fixture ``media`` crea este job en la base de datos
        self.reports: list[dict] = []
        self._cancel_after = cancel_after_reports

    def report(self, **kw):
        self.reports.append(kw)

    def check_cancelled(self):
        if self._cancel_after is not None and len(self.reports) >= self._cancel_after:
            raise JobCancelled


def make_takeout(path: Path, extra: dict[str, bytes] | None = None) -> Path:
    files = {
        f"{ALBUM}/IMG_0001.HEIC": b"heic-1",
        f"{ALBUM}/IMG_0001.HEIC.supplemental-metadata.json": json.dumps({"title": "IMG_0001.HEIC"}).encode(),
        f"{ALBUM}/VID_0002.MP4": b"video-2" * 10,
        f"{ALBUM}/metadata.json": b"{}",
        "Takeout/Google Fotos/Fotos de 2023/IMG_0003.jpg": b"jpg-3",
        "Takeout/archive_browser.html": b"<html>",
        "__MACOSX/Takeout/._IMG_0001.HEIC": b"junk",
        "Takeout/Google Fotos/.DS_Store": b"junk",
        **(extra or {}),
    }
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return path


@pytest.fixture
def media(tmp_path) -> MediaRepository:
    db = Database(tmp_path / "criba.db")
    db.migrate()
    with db.connect() as conn:  # items.job_id tiene clave foránea a trabajos
        conn.execute("INSERT INTO trabajos (id, type, status, created_at) "
                     "VALUES (?, 'ingest_takeout', 'RUNNING', 'now')", (JOB_ID,))
    return MediaRepository(db)


def run(media, tmp_path, paths, ctx=None):
    return takeout.ingest(ctx or FakeCtx(), {"paths": [str(p) for p in paths]},
                          media=media, staging_root=tmp_path / "staging")


# --- clasificación y seguridad -------------------------------------------------

@pytest.mark.parametrize("name,kind", [("a.HEIC", Kind.PHOTO), ("b.jpeg", Kind.PHOTO), ("c.dng", Kind.PHOTO),
                                       ("d.MOV", Kind.VIDEO), ("e.mp4", Kind.VIDEO), ("f.html", None),
                                       ("g.json", None)])
def test_clasifica_por_extension(name, kind):
    assert takeout.classify(name) == kind


@pytest.mark.parametrize("name", ["../fuera.jpg", "/abs/x.jpg", "a/../../x.jpg", "C:/win/x.jpg"])
def test_rechaza_rutas_que_se_salen(name):
    assert takeout.safe_inner_path(name) is None


def test_escanear_sin_extraer(tmp_path):
    result = takeout.scan([make_takeout(tmp_path / "takeout-001.zip")])
    assert {e.kind for e in result.media} == {Kind.PHOTO, Kind.VIDEO}
    assert len(result.media) == 3
    assert sum(1 for e in result.entries if e.kind is None) == 2  # los dos .json
    assert "Takeout/archive_browser.html" in result.skipped
    assert any("__MACOSX" in s for s in result.skipped)
    assert not (tmp_path / "staging").exists()


def test_zip_slip_se_ignora(tmp_path, media):
    z = make_takeout(tmp_path / "t.zip", {"../../malo.jpg": b"x"})
    result = run(media, tmp_path, [z])
    assert result["skipped"] >= 1
    assert not (tmp_path / "malo.jpg").exists()


# --- ingesta desde ZIP --------------------------------------------------------------

def test_ingesta_zip_extrae_y_registra(tmp_path, media):
    result = run(media, tmp_path, [make_takeout(tmp_path / "takeout-001.zip")])
    assert result["photos"] == 2 and result["videos"] == 1 and result["sidecars"] == 2

    items = media.list(source=Source.TAKEOUT)
    heic = next(i for i in items if i.filename == "IMG_0001.HEIC")
    assert heic.source_ref == f"takeout-001.zip::{ALBUM}/IMG_0001.HEIC"
    assert Path(heic.local_path).read_bytes() == b"heic-1"
    # el .json queda junto a su foto, para T-105
    assert Path(heic.local_path + ".supplemental-metadata.json").exists()
    assert heic.size_bytes == 6 and heic.job_id == JOB_ID


def test_reingerir_no_duplica(tmp_path, media):
    z = make_takeout(tmp_path / "takeout-001.zip")
    run(media, tmp_path, [z])
    run(media, tmp_path, [z])
    assert media.count(source=Source.TAKEOUT) == 3


def test_varios_zip_partidos(tmp_path, media):
    z1 = make_takeout(tmp_path / "takeout-001.zip")
    z2 = tmp_path / "takeout-002.zip"
    with zipfile.ZipFile(z2, "w") as zf:
        zf.writestr(f"{ALBUM}/IMG_0009.jpg", b"jpg-9")
    result = run(media, tmp_path, [z1, z2])
    assert result["items"] == 4
    paths = {Path(i.local_path).parts[-5] for i in media.list()}  # subcarpeta 0 / 1 por ZIP
    assert paths == {"0", "1"}


def test_progreso_avanza_hasta_el_final(tmp_path, media):
    ctx = FakeCtx()
    run(media, tmp_path, [make_takeout(tmp_path / "t.zip")], ctx)
    progresos = [r["progress"] for r in ctx.reports if r.get("progress") is not None]
    assert progresos == sorted(progresos) and progresos[-1] == pytest.approx(1.0)


def test_cancelar_a_mitad(tmp_path, media):
    with pytest.raises(JobCancelled):
        run(media, tmp_path, [make_takeout(tmp_path / "t.zip")], FakeCtx(cancel_after_reports=2))
    assert media.count() < 3


def test_sin_espacio_en_disco_no_extrae_nada(tmp_path, media, monkeypatch):
    monkeypatch.setattr(takeout.shutil, "disk_usage", lambda p: type("U", (), {"free": 10})())
    with pytest.raises(OSError, match="Espacio insuficiente"):
        run(media, tmp_path, [make_takeout(tmp_path / "t.zip")])
    assert media.count() == 0


def test_rutas_inexistentes_o_no_zip(tmp_path, media):
    with pytest.raises(FileNotFoundError):
        run(media, tmp_path, [tmp_path / "no.zip"])
    (tmp_path / "x.txt").write_text("hola")
    with pytest.raises(ValueError):
        run(media, tmp_path, [tmp_path / "x.txt"])


def test_zip_grande_sin_cargarlo_en_memoria(tmp_path, media):
    """64 MiB descomprimidos (vídeo de ceros, ZIP deflate pequeño): el pico de memoria se queda en pocos MiB."""
    big = tmp_path / "grande.zip"
    size = 64 * 1024 * 1024
    with zipfile.ZipFile(big, "w", zipfile.ZIP_DEFLATED) as zf:
        with zf.open(f"{ALBUM}/VID_GRANDE.MOV", "w") as dst:
            for _ in range(size // takeout.CHUNK):
                dst.write(b"\0" * takeout.CHUNK)
    tracemalloc.start()
    try:
        run(media, tmp_path, [big])
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    item = media.list()[0]
    assert Path(item.local_path).stat().st_size == size
    assert peak < 16 * 1024 * 1024, f"pico de memoria {peak / 1024 ** 2:.1f} MiB"


# --- ingesta desde carpeta ----------------------------------------------------------

def test_carpeta_no_copia_nada(tmp_path, media):
    root = tmp_path / "Takeout descomprimido"
    with zipfile.ZipFile(make_takeout(tmp_path / "t.zip")) as zf:
        zf.extractall(root)
    result = run(media, tmp_path, [root])
    assert result["items"] == 3 and result["staging_dir"] is None
    heic = next(i for i in media.list() if i.filename == "IMG_0001.HEIC")
    assert Path(heic.local_path) == root / ALBUM / "IMG_0001.HEIC"
    assert not (tmp_path / "staging").exists()


# --- API ------------------------------------------------------------------------

def test_api_ingesta_takeout(client, tmp_path):
    from tests.conftest import TOKEN
    auth = {"Authorization": f"Bearer {TOKEN}"}
    z = make_takeout(tmp_path / "takeout-001.zip")
    job = client.post("/api/v1/ingesta/takeout", json={"rutas": [str(z)]}, headers=auth).json()
    done = client.app.state.jobs.wait(job["id"], timeout=10)
    assert done.status == "DONE" and done.result["items"] == 3
    assert client.post("/api/v1/ingesta/takeout", json={"rutas": [str(tmp_path / "no.zip")]},
                       headers=auth).status_code == 422
    assert client.post("/api/v1/ingesta/takeout", json={"rutas": []}, headers=auth).status_code == 422
