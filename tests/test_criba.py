"""Criba personal de un Takeout: duplicados, ráfagas, borrosas, capturas, WhatsApp e informe."""
import csv
import json
import zipfile

import pytest

np = pytest.importorskip("numpy")
Image = pytest.importorskip("PIL.Image")
ImageFilter = pytest.importorskip("PIL.ImageFilter")

from cribaengine.photos import criba  # noqa: E402 — después de importorskip


def _foto(path, semilla, size=(800, 600), blur=0, exif_camara=True, fmt="JPEG"):
    rng = np.random.default_rng(semilla)
    # Bloques de colores: imagen con estructura (pHash estable) y bordes nítidos.
    base = rng.integers(0, 255, (12, 16, 3), dtype=np.uint8)
    img = Image.fromarray(base).resize(size, Image.NEAREST)
    if blur:
        img = img.filter(ImageFilter.GaussianBlur(blur))
    path.parent.mkdir(parents=True, exist_ok=True)
    kw = {}
    if exif_camara and fmt == "JPEG":
        exif = Image.Exif()
        exif[271], exif[272] = "Google", "Pixel 8"
        kw["exif"] = exif
    img.save(path, fmt, quality=92, **kw)
    return path


def _json(foto, epoch):
    foto.with_name(foto.name + ".supplemental-metadata.json").write_text(
        json.dumps({"title": foto.name, "photoTakenTime": {"timestamp": str(epoch)}}), encoding="utf-8")


@pytest.fixture
def takeout(tmp_path):
    raiz = tmp_path / "Takeout" / "Google Fotos"
    anio = raiz / "Photos from 2024"
    # a) Foto normal, también en un álbum (duplicado exacto).
    a = _foto(anio / "IMG_0001.jpg", 1)
    _json(a, 1_700_000_000)
    album = raiz / "Vacaciones"
    album.mkdir(parents=True)
    (album / "IMG_0001.jpg").write_bytes(a.read_bytes())
    _json(album / "IMG_0001.jpg", 1_700_000_000)
    # b) La misma foto recomprimida a menos resolución (casi duplicado).
    b = anio / "IMG_0001_peque.jpg"
    Image.open(a).resize((400, 300)).save(b, "JPEG", quality=60)
    _json(b, 1_700_000_500)
    # c) Ráfaga: dos fotos casi iguales con 1 s de diferencia.
    c1 = _foto(anio / "PXL_20240101_100000.jpg", 7)
    _json(c1, 1_700_100_000)
    img = Image.open(c1).convert("RGB")
    arr = np.asarray(img).copy()
    arr[0:60, 0:60] = 0  # pequeño cambio
    c2 = anio / "PXL_20240101_100001.jpg"
    Image.fromarray(arr).save(c2, "JPEG", quality=85)
    _json(c2, 1_700_100_001)
    # d) Borrosa.
    d = _foto(anio / "IMG_0099.jpg", 20, blur=12)
    _json(d, 1_700_200_000)
    # e) Captura de pantalla por nombre y por resolución sin cámara.
    e1 = _foto(anio / "Screenshot_20240101-101010.png", 30, size=(1080, 2400), exif_camara=False, fmt="PNG")
    _json(e1, 1_700_300_000)
    e2 = _foto(anio / "foto_rara.jpg", 31, size=(1170, 2532), exif_camara=False)
    _json(e2, 1_700_300_100)
    # f) WhatsApp.
    f = _foto(anio / "IMG-20240101-WA0003.jpg", 40, exif_camara=False)
    _json(f, 1_700_400_000)
    # g) Vídeo duplicado exacto y fichero roto.
    (anio / "VID_1.mp4").write_bytes(b"video" * 1000)
    (album / "VID_1.mp4").write_bytes(b"video" * 1000)
    (anio / "rota.jpg").write_bytes(b"no soy una imagen")
    return tmp_path / "Takeout"


def _por_nombre(salida):
    with open(salida / "criba.csv", encoding="utf-8") as fh:
        return {r["rel"]: r for r in csv.DictReader(fh)}


def test_criba_propone_lo_esperado(takeout, tmp_path):
    salida = tmp_path / "salida"
    datos = criba.ejecutar([takeout], salida, procesos=1, avisar=lambda *_: None)
    filas = _por_nombre(salida)
    anio = "Google Fotos/Photos from 2024/"

    buena = filas[anio + "IMG_0001.jpg"]
    assert buena["accion"] == "conservar"
    assert buena["albumes"] == "Vacaciones"
    assert filas["Google Fotos/Vacaciones/IMG_0001.jpg"]["motivo"] == "duplicado exacto"
    assert filas[anio + "IMG_0001_peque.jpg"]["motivo"] == "casi duplicado"
    assert filas[anio + "IMG_0001_peque.jpg"]["conservada"] == anio + "IMG_0001.jpg"

    rafaga = {filas[anio + "PXL_20240101_100000.jpg"]["accion"], filas[anio + "PXL_20240101_100001.jpg"]["accion"]}
    assert rafaga == {"conservar", "apartar"}

    assert "borrosa" in filas[anio + "IMG_0099.jpg"]["motivo"]
    assert "captura" in filas[anio + "Screenshot_20240101-101010.png"]["motivo"]
    assert "captura" in filas[anio + "foto_rara.jpg"]["motivo"]
    assert "WhatsApp" in filas[anio + "IMG-20240101-WA0003.jpg"]["motivo"]

    assert filas["Google Fotos/Vacaciones/VID_1.mp4"]["motivo"] == "duplicado exacto"
    assert filas[anio + "VID_1.mp4"]["accion"] == "conservar"
    assert filas[anio + "rota.jpg"]["accion"] == "conservar"
    assert filas[anio + "rota.jpg"]["error"]

    assert datos["ficheros"] == 12 and datos["errores"] == 1
    assert (salida / "informe.html").read_text(encoding="utf-8").count("<figure") >= 7
    assert any((salida / "miniaturas").iterdir())


def test_no_toca_los_originales_y_es_reanudable(takeout, tmp_path):
    antes = {p: p.read_bytes() for p in takeout.rglob("*") if p.is_file()}
    salida = tmp_path / "salida"
    criba.ejecutar([takeout], salida, procesos=1, avisar=lambda *_: None)
    mensajes = []
    criba.ejecutar([takeout], salida, procesos=1, avisar=mensajes.append)
    assert any("quedan 0" in m for m in mensajes)
    despues = {p: p.read_bytes() for p in takeout.rglob("*") if p.is_file()}
    assert antes == despues


def test_lee_zip(takeout, tmp_path):
    zpath = tmp_path / "takeout-001.zip"
    with zipfile.ZipFile(zpath, "w") as zf:
        for p in takeout.rglob("*"):
            if p.is_file():
                zf.write(p, "Takeout/" + p.relative_to(takeout).as_posix())
    datos = criba.ejecutar([zpath], tmp_path / "salida", procesos=1, avisar=lambda *_: None)
    assert datos["ficheros"] == 12


def test_nitidez_y_distancia():
    nitida = np.tile([0, 255], (50, 25)).astype(float)
    plana = np.full((50, 50), 128.0)
    assert criba.nitidez_laplaciano(nitida) > criba.nitidez_laplaciano(plana) == 0
    assert criba.distancia("ff00", "ff01") == 1
    assert criba.album_de("Google Fotos/Photos from 2019/a.jpg") is None
    assert criba.album_de("Google Fotos/Boda Ana/a.jpg") == "Boda Ana"
