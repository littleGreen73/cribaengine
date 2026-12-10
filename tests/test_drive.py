"""T-107 · DriveSource. Hecho cuando: CA-02 (cuota) y CA-03 (500 fotos listadas sin descargar).

Drive se simula con una sesión falsa que responde como la API REST v3: nada sale a Internet.
"""
import re

import pytest

from cribaengine.core.models import Kind, Source
from cribaengine.sources import drive
from cribaengine.sources.drive import DriveClient, DriveError, to_media_item
from tests.test_takeout import FakeCtx, media  # noqa: F401  (fixture)


class Resp:
    def __init__(self, status: int, body: dict):
        self.status_code, self._body = status, body

    def json(self):
        return self._body


class FakeDrive:
    """Árbol de carpetas en memoria que responde a ``about`` y ``files`` como Drive (paginando)."""

    def __init__(self, page_size: int = 100):
        self.folders: dict[str, list[tuple[str, str]]] = {"root": []}   # padre → [(id, nombre)]
        self.files: dict[str, list[dict]] = {"root": []}                # carpeta → ficheros
        self.page_size = page_size
        self.calls: list[tuple[str, dict]] = []
        self.failures: list[Resp] = []                                  # respuestas de error a devolver antes

    def add_folder(self, parent: str, fid: str, name: str):
        self.folders.setdefault(parent, []).append((fid, name))
        self.folders.setdefault(fid, [])
        self.files.setdefault(fid, [])

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, dict(params or {})))
        if self.failures:
            return self.failures.pop(0)
        if url.endswith("/about"):
            return Resp(200, {"storageQuota": {"limit": "16106127360", "usage": "14092378112",
                                               "usageInDrive": "9663676416", "usageInDriveTrash": "536870912"}})
        parent = re.search(r"'([^']+)' in parents", params["q"]).group(1)
        if "folder" in params["q"]:
            rows = [{"id": i, "name": n} for i, n in self.folders.get(parent, [])]
        else:
            rows = self.files.get(parent, [])
        start = int(params.get("pageToken", 0))
        page = rows[start:start + self.page_size]
        body = {"files": page}
        if start + self.page_size < len(rows):
            body["nextPageToken"] = str(start + self.page_size)
        return Resp(200, body)


def photo(i: int, **kw) -> dict:
    return {"id": f"p{i}", "name": f"IMG_{i:04d}.jpg", "mimeType": "image/jpeg", "size": "2048",
            "md5Checksum": f"md5-{i}", "createdTime": "2024-07-01T10:00:00.000Z",
            "imageMediaMetadata": {"width": 4032, "height": 3024, "time": "2019:06:24 11:00:00"}, **kw}


@pytest.fixture
def fake() -> FakeDrive:
    return FakeDrive()


@pytest.fixture
def drv(fake) -> DriveClient:
    return DriveClient(fake, sleep=lambda s: None)


# --- cuota y carpetas (CA-02) ------------------------------------------------------

def test_cuota(drv):
    q = drv.quota()
    assert q.limit == 15 * 1024 ** 3 and q.usage == 14092378112
    assert q.usage_in_drive == 9 * 1024 ** 3 and q.usage_in_trash == 512 * 1024 ** 2


def test_cuota_sin_limite(fake, drv, monkeypatch):
    monkeypatch.setattr(fake, "get", lambda *a, **k: Resp(200, {"storageQuota": {"usage": "1"}}))
    assert drv.quota().limit is None


def test_carpetas_paginadas(fake, drv):
    fake.page_size = 2
    for i in range(5):
        fake.add_folder("root", f"f{i}", f"Carpeta {i}")
    assert [f.name for f in drv.folders()] == [f"Carpeta {i}" for i in range(5)]
    assert sum(1 for url, _ in fake.calls if url.endswith("/files")) == 3


def test_comillas_en_ids_no_rompen_la_consulta(fake, drv):
    drv.folders("it's")
    assert "'it\\'s' in parents" in fake.calls[-1][1]["q"]


# --- reintentos -------------------------------------------------------------------------

def test_reintenta_errores_temporales(fake, drv):
    fake.failures = [Resp(503, {}), Resp(403, {"error": {"errors": [{"reason": "userRateLimitExceeded"}]}})]
    assert drv.quota().usage > 0
    assert len(fake.calls) == 3


def test_no_reintenta_errores_definitivos(fake, drv):
    fake.failures = [Resp(404, {"error": {"errors": [{"reason": "notFound"}]}})]
    with pytest.raises(DriveError, match="404 notFound"):
        drv.quota()
    assert len(fake.calls) == 1


def test_se_rinde_tras_cinco_intentos(fake, drv):
    fake.failures = [Resp(500, {})] * 5
    with pytest.raises(DriveError, match="500"):
        drv.quota()


# --- de fichero de Drive a MediaItem ---------------------------------------------------

def test_foto_con_fecha_exif():
    item = to_media_item(photo(1))
    assert item.source is Source.DRIVE and item.source_ref == "p1" and item.kind is Kind.PHOTO
    assert item.md5 == "md5-1" and item.size_bytes == 2048 and (item.width, item.height) == (4032, 3024)
    assert item.taken_at == "2019-06-24T11:00:00+00:00" and item.local_path is None


def test_video_con_duracion_y_fecha_de_subida():
    item = to_media_item({"id": "v1", "name": "VID.mp4", "mimeType": "video/mp4", "size": "10",
                          "createdTime": "2024-07-01T10:00:00.000Z",
                          "videoMediaMetadata": {"width": 1920, "height": 1080, "durationMillis": "12500"}})
    assert item.kind is Kind.VIDEO and item.duration == 12.5
    assert item.taken_at == "2024-07-01T10:00:00+00:00"


def test_ignora_lo_que_no_es_foto_ni_video():
    assert to_media_item({"id": "d", "name": "a.pdf", "mimeType": "application/pdf"}) is None


# --- ingesta (CA-03) --------------------------------------------------------------------

def test_ingesta_500_fotos_sin_descargar(fake, drv, media):  # noqa: F811
    fake.add_folder("root", "fotos", "Fotos")
    fake.files["fotos"] = [photo(i) for i in range(500)]
    result = drive.ingest(FakeCtx(), {"folder_ids": ["fotos"]}, media=media, client_factory=lambda: drv)
    assert result["photos"] == 500
    assert media.count(source=Source.DRIVE) == 500
    # solo llamadas de listado: ninguna descarga (alt=media) ni files.get
    assert all(url.endswith(("/files", "/about")) and "alt" not in p for url, p in fake.calls)


def test_ingesta_recursiva_y_sin_repetir(fake, drv, media):  # noqa: F811
    fake.add_folder("root", "a", "A")
    fake.add_folder("a", "b", "B")
    fake.files["root"] = [photo(1)]
    fake.files["a"] = [photo(2)]
    fake.files["b"] = [photo(3), {"id": "x", "name": "doc.pdf", "mimeType": "application/pdf"}]
    result = drive.ingest(FakeCtx(), {}, media=media, client_factory=lambda: drv)
    assert result["items"] == 3 and result["folders"] == 3
    drive.ingest(FakeCtx(), {}, media=media, client_factory=lambda: drv)
    assert media.count(source=Source.DRIVE) == 3


def test_ingesta_no_recursiva(fake, drv, media):  # noqa: F811
    fake.add_folder("root", "a", "A")
    fake.files["root"] = [photo(1)]
    fake.files["a"] = [photo(2)]
    result = drive.ingest(FakeCtx(), {"recursive": False}, media=media, client_factory=lambda: drv)
    assert result["items"] == 1


# --- API ----------------------------------------------------------------------------------

def test_api_sin_cuenta_conectada_409(client_api):
    h, c = client_api
    assert c.get("/api/v1/fuentes/google/cuota", headers=h).status_code == 409
    assert c.post("/api/v1/ingesta/drive", json={}, headers=h).status_code == 409


def test_api_cuota_carpetas_e_ingesta(client_api, fake, monkeypatch):
    h, c = client_api
    fake.add_folder("root", "fotos", "Fotos")
    fake.files["fotos"] = [photo(i) for i in range(3)]
    c.app.state.drive_client = lambda: DriveClient(fake, sleep=lambda s: None)
    monkeypatch.setattr(c.app.state.google, "status",
                        lambda: type("S", (), {"connected": True})())
    assert c.get("/api/v1/fuentes/google/cuota", headers=h).json()["limite"] == 15 * 1024 ** 3
    assert c.get("/api/v1/fuentes/google/carpetas", headers=h).json() == [{"id": "fotos", "nombre": "Fotos"}]
    job = c.post("/api/v1/ingesta/drive", json={"carpetas": ["fotos"]}, headers=h).json()
    done = c.app.state.jobs.wait(job["id"], timeout=10)
    assert done.status == "DONE" and done.result["photos"] == 3


@pytest.fixture
def client_api(client):  # ``client`` = TestClient de conftest
    from tests.conftest import TOKEN
    return {"Authorization": f"Bearer {TOKEN}"}, client
