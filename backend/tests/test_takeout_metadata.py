"""T-105 · Fechas desde los .json de Takeout. Hecho cuando: CA-04 (fechas correctas)."""
import json
import zipfile
from datetime import UTC, datetime
from pathlib import Path

import pytest

from photonlocal.core.models import Source
from photonlocal.sources import takeout
from photonlocal.sources.takeout_metadata import (DateSource, date_from_filename, find_sidecar,
                                                  parse_sidecar, resolve_taken_at, split_counter,
                                                  strip_edited)
from tests.test_takeout import FakeCtx, media  # noqa: F401  (fixture)

TS_2019 = 1561374000  # 2019-06-24 11:00:00 UTC
TS_2024 = 1719831600  # 2024-07-01 11:00:00 UTC


def sidecar(taken: int | None = TS_2019, created: int | None = TS_2024, **extra) -> bytes:
    data = {"title": "x", **extra}
    if taken is not None:
        data["photoTakenTime"] = {"timestamp": str(taken), "formatted": "…"}
    if created is not None:
        data["creationTime"] = {"timestamp": str(created), "formatted": "…"}
    return json.dumps(data).encode()


def touch(folder: Path, files: dict[str, bytes]) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (folder / name).write_bytes(data)
    return folder


# --- nombres ---------------------------------------------------------------------

def test_separar_contador():
    assert split_counter("IMG_0001(1).jpg") == ("IMG_0001.jpg", 1)
    assert split_counter("IMG_0001.jpg") == ("IMG_0001.jpg", 0)
    assert split_counter("Foto (12).HEIC") == ("Foto .HEIC", 12)


def test_quitar_sufijo_de_editada():
    assert strip_edited("IMG_0001-editado.jpg") == "IMG_0001.jpg"
    assert strip_edited("IMG_0001-EDITED.jpg") == "IMG_0001.jpg"
    assert strip_edited("IMG_0001.jpg") == "IMG_0001.jpg"


@pytest.mark.parametrize("media_name,json_name", [
    ("IMG_0001.jpg", "IMG_0001.jpg.json"),                                         # clásico
    ("IMG_0001.HEIC", "IMG_0001.HEIC.supplemental-metadata.json"),                 # desde 2024
    ("IMG_20230115_142233.jpg", "IMG_20230115_142233.jpg.supplemental-metad.json"),  # recortado
    ("IMG_20230115_142233_HDR.jpg", "IMG_20230115_142233_HDR.jpg.suppl.json"),       # muy recortado
    ("Original_nombre_muy_largo_de_una_foto_del_movil_2023.jpg",
     "Original_nombre_muy_largo_de_una_foto_del_mov.json"),                         # nombre largo
    ("IMG_0001(1).jpg", "IMG_0001.jpg(1).json"),                                   # duplicado
    ("IMG_0001(1).jpg", "IMG_0001.jpg.supplemental-metadata(1).json"),
    ("IMG_0001-editado.jpg", "IMG_0001.jpg.supplemental-metadata.json"),            # editada
])
def test_encuentra_el_json(tmp_path, media_name, json_name):
    folder = touch(tmp_path, {media_name: b"x", json_name: sidecar()})
    assert find_sidecar(folder / media_name) == folder / json_name


def test_duplicado_no_usa_el_json_del_original(tmp_path):
    folder = touch(tmp_path, {"IMG_0001.jpg": b"a", "IMG_0001(1).jpg": b"b",
                              "IMG_0001.jpg.json": sidecar(TS_2019), "IMG_0001.jpg(1).json": sidecar(TS_2024)})
    assert find_sidecar(folder / "IMG_0001.jpg").name == "IMG_0001.jpg.json"
    assert find_sidecar(folder / "IMG_0001(1).jpg").name == "IMG_0001.jpg(1).json"


def test_no_confunde_prefijos_cortos(tmp_path):
    folder = touch(tmp_path, {"IMG_1.jpg": b"a", "IMG_10.jpg": b"b", "IMG_1.jpg.json": sidecar()})
    assert find_sidecar(folder / "IMG_10.jpg") is None


def test_video_de_live_photo_usa_el_json_de_la_foto(tmp_path):
    folder = touch(tmp_path, {"IMG_0001.HEIC": b"a", "IMG_0001.MP4": b"b",
                              "IMG_0001.HEIC.supplemental-metadata.json": sidecar()})
    assert find_sidecar(folder / "IMG_0001.MP4").name == "IMG_0001.HEIC.supplemental-metadata.json"


def test_metadata_json_del_album_no_se_empareja(tmp_path):
    folder = touch(tmp_path, {"foto.jpg": b"a", "metadata.json": b"{}"})
    assert find_sidecar(folder / "foto.jpg") is None


# --- contenido del .json -------------------------------------------------------------

def test_lee_fecha_titulo_y_gps(tmp_path):
    path = tmp_path / "a.json"
    path.write_bytes(sidecar(geoData={"latitude": 41.67, "longitude": -3.69, "altitude": 800}))
    meta = parse_sidecar(path)
    assert meta.taken_at == datetime(2019, 6, 24, 11, 0, tzinfo=UTC)
    assert meta.created_at == datetime(2024, 7, 1, 11, 0, tzinfo=UTC)
    assert (meta.latitude, meta.longitude) == (41.67, -3.69)


def test_gps_a_cero_se_ignora(tmp_path):
    path = tmp_path / "a.json"
    path.write_bytes(sidecar(geoData={"latitude": 0.0, "longitude": 0.0}))
    assert parse_sidecar(path).latitude is None


@pytest.mark.parametrize("content", [b"no es json", b"[]", json.dumps({"photoTakenTime": {"timestamp": "abc"}}).encode()])
def test_json_roto_no_rompe(tmp_path, content):
    path = tmp_path / "a.json"
    path.write_bytes(content)
    assert parse_sidecar(path).taken_at is None


@pytest.mark.parametrize("name,expected", [
    ("IMG_20240101_123456.jpg", datetime(2024, 1, 1, 12, 34, 56, tzinfo=UTC)),
    ("PXL_20231231_235959123.jpg", datetime(2023, 12, 31, 23, 59, 59, tzinfo=UTC)),
    ("Screenshot_20220315-081500_Chrome.png", datetime(2022, 3, 15, 8, 15, tzinfo=UTC)),
    ("2021-08-09 18.30.00.jpg", datetime(2021, 8, 9, 18, 30, tzinfo=UTC)),
    ("IMG-20200102-WA0007.jpg", datetime(2020, 1, 2, tzinfo=UTC)),
    ("IMG_0001.jpg", None),
    ("IMG_20241399_999999.jpg", None),  # fecha imposible
])
def test_fecha_en_el_nombre(name, expected):
    assert date_from_filename(name) == expected


# --- orden de preferencia ------------------------------------------------------------

def test_prefiere_photo_taken_time(tmp_path):
    folder = touch(tmp_path, {"IMG_20240101_123456.jpg": b"x", "IMG_20240101_123456.jpg.json": sidecar(TS_2019)})
    assert resolve_taken_at(folder / "IMG_20240101_123456.jpg") == (datetime(2019, 6, 24, 11, tzinfo=UTC),
                                                                     DateSource.PHOTO_TAKEN)


def test_sin_photo_taken_usa_el_nombre_antes_que_la_subida(tmp_path):
    folder = touch(tmp_path, {"IMG_20240101_123456.jpg": b"x",
                              "IMG_20240101_123456.jpg.json": sidecar(taken=None, created=TS_2019)})
    assert resolve_taken_at(folder / "IMG_20240101_123456.jpg")[1] is DateSource.FILENAME


def test_ultimo_recurso_fecha_de_subida(tmp_path):
    folder = touch(tmp_path, {"foto.jpg": b"x", "foto.jpg.json": sidecar(taken=0, created=TS_2024)})
    assert resolve_taken_at(folder / "foto.jpg")[1] is DateSource.CREATION


def test_sin_datos(tmp_path):
    folder = touch(tmp_path, {"foto.jpg": b"x"})
    assert resolve_taken_at(folder / "foto.jpg") == (None, None)


# --- integrado en la ingesta ---------------------------------------------------------

def test_ingesta_guarda_las_fechas(tmp_path, media):  # noqa: F811
    album = "Takeout/Google Fotos/Viaje"
    z = tmp_path / "takeout-001.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr(f"{album}/IMG_0001.HEIC", b"a")                 # foto antes que su .json
        zf.writestr(f"{album}/IMG_0002.jpg", b"b")
        zf.writestr(f"{album}/IMG_20240101_123456.jpg", b"c")
        zf.writestr(f"{album}/IMG_0001.HEIC.supplemental-metadata.json", sidecar(TS_2019))
        zf.writestr(f"{album}/IMG_0002.jpg.json", sidecar(TS_2024))
    result = takeout.ingest(FakeCtx(), {"paths": [str(z)]}, media=media, staging_root=tmp_path / "staging")
    by_name = {i.filename: i.taken_at for i in media.list(source=Source.TAKEOUT)}
    assert by_name == {"IMG_0001.HEIC": "2019-06-24T11:00:00+00:00",
                       "IMG_0002.jpg": "2024-07-01T11:00:00+00:00",
                       "IMG_20240101_123456.jpg": "2024-01-01T12:34:56+00:00"}
    assert result["dates"] == {"photo_taken_time": 2, "filename": 1, "creation_time": 0, "undated": 0}
