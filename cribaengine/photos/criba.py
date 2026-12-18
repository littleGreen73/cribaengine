# ruff: noqa: E501  (plantilla HTML y CSS del informe en líneas largas)
"""Criba de una fototeca de Google Takeout (CribaLocal, uso personal).

Lee las fotos y vídeos de uno o varios Takeout (carpetas ya descomprimidas o ZIP) y propone qué
apartar, sin tocar nunca los originales:

* **Duplicado exacto:** mismo contenido (SHA-256). Takeout repite la misma foto en "Photos from AAAA"
  y en cada álbum; se conserva una y se anotan sus álbumes.
* **Casi duplicado:** la misma imagen recomprimida, redimensionada o editada (pHash, distancia ≤ 6).
* **Ráfaga:** fotos parecidas hechas con segundos de diferencia (pHash ≤ 18 y ≤ 3 s).
* **Borrosa:** poca nitidez (varianza del Laplaciano a 1024 px por debajo del umbral).
* **Captura de pantalla** y **WhatsApp:** por el nombre del fichero, la carpeta y la falta de cámara.

De cada grupo se propone conservar la mejor (resolución × nitidez × tamaño). El resultado es una
carpeta con ``criba.csv`` (una fila por fichero), ``resumen.json`` e ``informe.html`` con miniaturas,
donde se revisa y se descarga ``decisiones.csv``. Nada se mueve ni se borra.
"""
from __future__ import annotations

import csv
import hashlib
import html
import json
import logging
import os
import re
import zipfile
from collections import defaultdict
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import datetime
from itertools import pairwise
from pathlib import Path, PurePosixPath

from cribaengine.core.models import Kind
from cribaengine.sources.takeout import classify, is_junk, safe_inner_path
from cribaengine.sources.takeout_metadata import resolve_taken_at, strip_edited

log = logging.getLogger(__name__)

PHASH_CASI = 6          # distancia máxima entre casi duplicados (umbral de la documentación de Criba)
PHASH_RAFAGA = 18       # distancia máxima dentro de una ráfaga
SEGUNDOS_RAFAGA = 3     # separación máxima entre fotos de una ráfaga
NITIDEZ_MIN = 40.0      # por debajo, "borrosa" (varianza del Laplaciano a 1024 px)
LADO_ANALISIS = 1024
LADO_MINIATURA = 240

CAPTURA_RE = re.compile(r"(screenshot|captura|screen ?shot|scrn|pantallazo|screen_recording)", re.IGNORECASE)
WHATSAPP_RE = re.compile(r"^(IMG|VID|PTT|AUD|STK)-\d{8}-WA\d+", re.IGNORECASE)
# Resoluciones de pantalla habituales (lado corto, lado largo) de móviles, tablets y ordenadores.
PANTALLAS = {(750, 1334), (828, 1792), (1080, 1920), (1080, 2340), (1080, 2400), (1125, 2436),
             (1170, 2532), (1179, 2556), (1242, 2208), (1242, 2688), (1284, 2778), (1290, 2796),
             (1440, 2560), (1440, 3040), (1440, 3200), (1536, 2048), (1620, 2160), (1668, 2388),
             (2048, 2732), (1366, 768), (1920, 1080), (2560, 1440), (2560, 1600), (2880, 1800)}
PANTALLAS = {tuple(sorted(p)) for p in PANTALLAS}

ACCION_CONSERVAR = "conservar"
ACCION_APARTAR = "apartar"


@dataclass
class Ficha:
    ruta: str                       # ruta del fichero ya en disco
    rel: str                        # ruta relativa dentro del Takeout (para el informe)
    tipo: str                       # foto | video
    tamano: int
    sha256: str = ""
    ancho: int = 0
    alto: int = 0
    phash: str = ""
    nitidez: float = -1.0
    camara: str = ""
    fecha: str = ""                 # ISO; vacía si no se sabe
    captura: bool = False
    whatsapp: bool = False
    editada: bool = False
    error: str = ""
    # Lo que decide la criba
    accion: str = ACCION_CONSERVAR
    motivo: str = ""
    grupo: str = ""
    conservada: str = ""            # en un grupo, la ruta relativa de la que se conserva
    albumes: list[str] = field(default_factory=list)

    @property
    def pixeles(self) -> int:
        return self.ancho * self.alto


# --- entrada -------------------------------------------------------------------

def preparar_entrada(rutas: list[Path], trabajo: Path) -> list[tuple[Path, Path]]:
    """Devuelve (raíz, carpeta) de cada Takeout. Los ZIP se descomprimen en ``trabajo`` una sola vez."""
    raices = []
    for i, ruta in enumerate(rutas):
        if ruta.is_dir():
            raices.append((ruta, ruta))
        elif zipfile.is_zipfile(ruta):
            destino = trabajo / f"zip{i}-{ruta.stem}"
            marca = destino / ".extraido"
            if not marca.exists():
                with zipfile.ZipFile(ruta) as zf:
                    for info in zf.infolist():
                        seguro = safe_inner_path(info.filename)
                        if info.is_dir() or seguro is None or is_junk(info.filename):
                            continue
                        local = destino / seguro
                        local.parent.mkdir(parents=True, exist_ok=True)
                        with zf.open(info) as src, open(local, "wb") as dst:
                            while bloque := src.read(1024 * 1024):
                                dst.write(bloque)
                marca.touch()
            raices.append((destino, destino))
        else:
            raise ValueError(f"No es un ZIP ni una carpeta: {ruta}")
    return raices


def listar(raices: list[tuple[Path, Path]]) -> list[Ficha]:
    fichas = []
    for _raiz, carpeta in raices:
        for f in sorted(carpeta.rglob("*")):
            if not f.is_file() or is_junk(f.name):
                continue
            kind = classify(f.name)
            if kind is None:
                continue
            rel = f.relative_to(carpeta).as_posix()
            fichas.append(Ficha(ruta=str(f), rel=rel, tipo="foto" if kind is Kind.PHOTO else "video",
                                tamano=f.stat().st_size))
    return fichas


def album_de(rel: str) -> str | None:
    """Nombre del álbum según la carpeta de Takeout; ``None`` para "Photos from AAAA" y similares."""
    partes = PurePosixPath(rel).parts
    carpeta = partes[-2] if len(partes) >= 2 else ""
    if not carpeta or re.match(r"^(Photos from|Fotos de|Fotos del) \d{4}$", carpeta, re.IGNORECASE):
        return None
    if carpeta.lower() in {"google photos", "google fotos", "takeout"}:
        return None
    return carpeta


# --- análisis de un fichero (se ejecuta en procesos aparte) ----------------------------

def _sha256(ruta: str) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        while bloque := f.read(1024 * 1024):
            h.update(bloque)
    return h.hexdigest()


def nitidez_laplaciano(gris) -> float:
    """Varianza del Laplaciano (núcleo de 4 vecinos) sobre una imagen en grises como array float."""
    import numpy as np
    g = np.asarray(gris, dtype=np.float64)
    if g.shape[0] < 3 or g.shape[1] < 3:
        return 0.0
    lap = (g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:] - 4 * g[1:-1, 1:-1])
    return float(lap.var())


def es_pantalla(ancho: int, alto: int) -> bool:
    return tuple(sorted((ancho, alto))) in PANTALLAS


def analizar(ficha: Ficha) -> Ficha:
    try:
        ficha.sha256 = _sha256(ficha.ruta)
        nombre = PurePosixPath(ficha.rel).name
        ficha.whatsapp = bool(WHATSAPP_RE.match(nombre)) or "whatsapp" in ficha.rel.lower()
        ficha.editada = strip_edited(nombre) != nombre
        ruta = Path(ficha.ruta)
        fecha, _ = resolve_taken_at(ruta, [p.name for p in ruta.parent.iterdir()])
        ficha.fecha = fecha.isoformat() if fecha else ""
        if ficha.tipo == "foto":
            _analizar_imagen(ficha, nombre)
    except Exception as exc:  # noqa: BLE001 — un fichero roto no para la criba
        ficha.error = f"{type(exc).__name__}: {exc}"
    return ficha


def _analizar_imagen(ficha: Ficha, nombre: str) -> None:
    import imagehash
    from PIL import Image, ImageOps
    try:
        import pillow_heif
        pillow_heif.register_heif_opener()
    except ImportError:
        pass
    with Image.open(ficha.ruta) as img:
        ficha.ancho, ficha.alto = img.size
        exif = img.getexif()
        ficha.camara = " ".join(str(exif.get(t, "")).strip() for t in (271, 272)).strip()  # Make, Model
        img = ImageOps.exif_transpose(img)
        img.draft("RGB", (LADO_ANALISIS, LADO_ANALISIS))
        img = img.convert("RGB")
        img.thumbnail((LADO_ANALISIS, LADO_ANALISIS))
        ficha.phash = str(imagehash.phash(img))
        ficha.nitidez = round(nitidez_laplaciano(img.convert("L")), 1)
    ficha.captura = bool(CAPTURA_RE.search(nombre)) or bool(CAPTURA_RE.search(ficha.rel)) or (
        not ficha.camara and es_pantalla(ficha.ancho, ficha.alto)
        and PurePosixPath(nombre).suffix.lower() in {".png", ".jpg", ".jpeg"})


# --- agrupación ------------------------------------------------------------------

class _Union:
    def __init__(self, n: int):
        self.padre = list(range(n))

    def raiz(self, i: int) -> int:
        while self.padre[i] != i:
            self.padre[i] = self.padre[self.padre[i]]
            i = self.padre[i]
        return i

    def unir(self, a: int, b: int) -> None:
        ra, rb = self.raiz(a), self.raiz(b)
        if ra != rb:
            self.padre[rb] = ra


def distancia(a: str, b: str) -> int:
    return (int(a, 16) ^ int(b, 16)).bit_count()


class _BKTree:
    """Árbol BK para buscar pHash a distancia de Hamming ≤ r sin comparar todos con todos."""

    def __init__(self):
        self.raiz: tuple[int, str, dict] | None = None

    def add(self, idx: int, h: str) -> None:
        if self.raiz is None:
            self.raiz = (idx, h, {})
            return
        nodo = self.raiz
        while True:
            d = distancia(h, nodo[1])
            hijo = nodo[2].get(d)
            if hijo is None:
                nodo[2][d] = (idx, h, {})
                return
            nodo = hijo

    def buscar(self, h: str, r: int) -> list[int]:
        res, pila = [], [self.raiz] if self.raiz else []
        while pila:
            idx, hh, hijos = pila.pop()
            d = distancia(h, hh)
            if d <= r:
                res.append(idx)
            pila.extend(n for k, n in hijos.items() if d - r <= k <= d + r)
        return res


def puntuacion(f: Ficha) -> tuple:
    """Mejor primero: más píxeles, más nitidez, la editada (es la que se ve en Google Fotos), más peso."""
    return (f.pixeles, max(f.nitidez, 0), f.editada, f.tamano, -len(f.rel))


def cribar(fichas: list[Ficha], nitidez_min: float = NITIDEZ_MIN) -> None:
    """Rellena ``accion``, ``motivo``, ``grupo``, ``conservada`` y ``albumes`` en cada ficha."""
    validas = [f for f in fichas if not f.error]

    # 1) Duplicados exactos: una sola ficha por contenido, con todos sus álbumes.
    por_sha: dict[str, list[Ficha]] = defaultdict(list)
    for f in validas:
        por_sha[f.sha256].append(f)
    unicas: list[Ficha] = []
    for n, (_sha, grupo) in enumerate(sorted(por_sha.items())):
        grupo.sort(key=lambda f: (album_de(f.rel) is not None, len(f.rel), f.rel))
        buena = grupo[0]
        buena.albumes = sorted({a for f in grupo if (a := album_de(f.rel))})
        unicas.append(buena)
        for f in grupo[1:]:
            f.accion, f.motivo, f.grupo, f.conservada = ACCION_APARTAR, "duplicado exacto", f"E{n}", buena.rel
        if len(grupo) > 1:
            buena.grupo = f"E{n}"

    # 2) Casi duplicados y ráfagas entre las fotos únicas.
    fotos = [f for f in unicas if f.tipo == "foto" and f.phash]
    union = _Union(len(fotos))
    arbol = _BKTree()
    for i, f in enumerate(fotos):
        for j in arbol.buscar(f.phash, PHASH_CASI):
            union.unir(j, i)
        arbol.add(i, f.phash)
    con_fecha = sorted((i for i, f in enumerate(fotos) if f.fecha), key=lambda i: fotos[i].fecha)
    for a, b in pairwise(con_fecha):
        fa, fb = fotos[a], fotos[b]
        segundos = (datetime.fromisoformat(fb.fecha) - datetime.fromisoformat(fa.fecha)).total_seconds()
        if segundos <= SEGUNDOS_RAFAGA and distancia(fa.phash, fb.phash) <= PHASH_RAFAGA:
            union.unir(a, b)
    grupos: dict[int, list[int]] = defaultdict(list)
    for i in range(len(fotos)):
        grupos[union.raiz(i)].append(i)
    n = 0
    for miembros in grupos.values():
        if len(miembros) < 2:
            continue
        n += 1
        orden = sorted(miembros, key=lambda i: puntuacion(fotos[i]), reverse=True)
        buena = fotos[orden[0]]
        buena.grupo = f"S{n}"
        buena.albumes = sorted({a for i in miembros for a in fotos[i].albumes})
        for i in orden[1:]:
            f = fotos[i]
            parecida = distancia(f.phash, buena.phash) <= PHASH_CASI
            f.accion, f.grupo, f.conservada = ACCION_APARTAR, f"S{n}", buena.rel
            f.motivo = "casi duplicado" if parecida else "ráfaga"

    # 3) Fotos sueltas de poca calidad (no se tocan las que ya decide un grupo).
    for f in unicas:
        if f.accion != ACCION_CONSERVAR or f.tipo != "foto":
            continue
        motivos = []
        if f.captura:
            motivos.append("captura de pantalla")
        if f.whatsapp:
            motivos.append("WhatsApp")
        if 0 <= f.nitidez < nitidez_min:
            motivos.append("borrosa")
        if motivos:
            f.accion, f.motivo = ACCION_APARTAR, ", ".join(motivos)

    for f in fichas:
        if f.error:
            f.accion, f.motivo = ACCION_CONSERVAR, "no se pudo leer; se conserva"


# --- salida ----------------------------------------------------------------------

COLUMNAS = ["rel", "tipo", "accion", "motivo", "grupo", "conservada", "albumes", "fecha", "ancho", "alto",
            "tamano", "nitidez", "camara", "sha256", "phash", "ruta", "error"]


def escribir_csv(fichas: list[Ficha], destino: Path) -> None:
    with open(destino, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNAS, extrasaction="ignore")
        w.writeheader()
        for fi in fichas:
            fila = asdict(fi)
            fila["albumes"] = " | ".join(fi.albumes)
            w.writerow(fila)


def resumen(fichas: list[Ficha]) -> dict:
    apartadas = [f for f in fichas if f.accion == ACCION_APARTAR]
    por_motivo: dict[str, int] = defaultdict(int)
    for f in apartadas:
        for m in f.motivo.split(", "):
            por_motivo[m] += 1
    def gb(n: int) -> float:
        return round(n / 1024 ** 3, 2)
    return {
        "ficheros": len(fichas),
        "fotos": sum(f.tipo == "foto" for f in fichas),
        "videos": sum(f.tipo == "video" for f in fichas),
        "conservar": len(fichas) - len(apartadas),
        "apartar": len(apartadas),
        "apartar_por_motivo": dict(sorted(por_motivo.items(), key=lambda kv: -kv[1])),
        "gb_total": gb(sum(f.tamano for f in fichas)),
        "gb_conservar": gb(sum(f.tamano for f in fichas if f.accion == ACCION_CONSERVAR)),
        "sin_fecha": sum(not f.fecha for f in fichas if f.accion == ACCION_CONSERVAR),
        "errores": sum(bool(f.error) for f in fichas),
    }


def _miniatura(ficha: Ficha, carpeta: Path) -> str:
    nombre = f"{ficha.sha256[:20]}.jpg"
    destino = carpeta / nombre
    if not destino.exists() and ficha.tipo == "foto" and not ficha.error:
        from PIL import Image, ImageOps
        try:
            with Image.open(ficha.ruta) as img:
                img = ImageOps.exif_transpose(img)
                img.draft("RGB", (LADO_MINIATURA * 2, LADO_MINIATURA * 2))
                img = img.convert("RGB")
                img.thumbnail((LADO_MINIATURA, LADO_MINIATURA))
                img.save(destino, "JPEG", quality=70)
        except Exception:  # noqa: BLE001 — sin miniatura, la tarjeta muestra el tipo
            return ""
    return f"miniaturas/{nombre}" if destino.exists() else ""


def escribir_informe(fichas: list[Ficha], salida: Path) -> None:
    mini = salida / "miniaturas"
    mini.mkdir(exist_ok=True)
    datos = resumen(fichas)
    por_rel = {f.rel: f for f in fichas}
    secciones: dict[str, list[Ficha]] = defaultdict(list)
    for f in fichas:
        if f.accion == ACCION_APARTAR:
            secciones[f.motivo.split(", ")[0]].append(f)

    def tarjeta(f: Ficha, apartada: bool) -> str:
        src = _miniatura(f, mini)
        img = f'<img loading="lazy" src="{html.escape(src)}" alt="">' if src else f'<div class="sin">{f.tipo}</div>'
        info = f"{f.ancho}×{f.alto} · nitidez {f.nitidez:g}" if f.tipo == "foto" else f"{f.tamano / 1e6:.1f} MB"
        check = (f'<label><input type="checkbox" class="salvar" data-rel="{html.escape(f.rel)}"> Conservar</label>'
                 if apartada else '<span class="ok">Se conserva</span>')
        return (f'<figure class="{"ap" if apartada else "co"}">{img}<figcaption>'
                f'<b title="{html.escape(f.rel)}">{html.escape(PurePosixPath(f.rel).name)}</b>'
                f'<small>{html.escape(f.fecha[:16].replace("T", " "))} · {info}</small>'
                f'<small>{html.escape(f.motivo)}</small>{check}</figcaption></figure>')

    partes = []
    for motivo, lista in sorted(secciones.items(), key=lambda kv: -len(kv[1])):
        partes.append(f'<h2 id="{html.escape(motivo)}">{html.escape(motivo.capitalize())} · {len(lista)}</h2>')
        if motivo in {"casi duplicado", "ráfaga", "duplicado exacto"}:
            por_grupo: dict[str, list[Ficha]] = defaultdict(list)
            for f in lista:
                por_grupo[f.grupo].append(f)
            limite = 300 if motivo == "duplicado exacto" else None
            for miembros in list(por_grupo.values())[:limite]:
                buena = por_rel[miembros[0].conservada]
                partes.append('<div class="grupo">' + tarjeta(buena, False)
                              + "".join(tarjeta(f, True) for f in miembros) + "</div>")
            if limite and len(por_grupo) > limite:
                partes.append(f"<p>Y {len(por_grupo) - limite} grupos más de copias idénticas (en criba.csv).</p>")
        else:
            partes.append('<div class="rejilla">' + "".join(tarjeta(f, True) for f in lista) + "</div>")

    filas = "".join(f"<tr><td>{html.escape(k)}</td><td>{v}</td></tr>" for k, v in datos["apartar_por_motivo"].items())
    doc = f"""<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Criba · informe</title>
<style>
:root{{--papel:#FAF7F1;--alto:#FFFDF8;--tinta:#131A2A;--suave:#5A6172;--norte:#1D3461;--grana:#A6122B;--oro:#E0A82E;--salvia:#2F6355;--linea:#E3DCCF}}
body{{margin:0;background:var(--papel);color:var(--tinta);font:15px/1.5 "Atkinson Hyperlegible Next",Verdana,sans-serif}}
header{{background:var(--norte);color:#FAF7F1;padding:20px 24px;position:sticky;top:0;z-index:2;display:flex;gap:16px;align-items:center;flex-wrap:wrap}}
header h1{{margin:0;font:800 24px "Bricolage Grotesque","Arial Black",sans-serif;margin-right:auto}}
button{{font:inherit;font-weight:700;background:var(--grana);color:#FAF7F1;border:0;padding:8px 14px;cursor:pointer}}
main{{padding:24px;max-width:1400px;margin:0 auto}}
h2{{font:800 22px "Bricolage Grotesque","Arial Black",sans-serif;color:var(--norte);border-bottom:1px solid var(--linea);padding-bottom:6px;margin-top:40px}}
table{{border-collapse:collapse}}td{{border:1px solid var(--linea);padding:4px 10px}}
.cifras{{display:flex;gap:16px;flex-wrap:wrap}}.cifras div{{background:var(--alto);border-top:4px solid var(--norte);padding:10px 16px}}.cifras b{{display:block;font-size:24px}}
.rejilla,.grupo{{display:flex;flex-wrap:wrap;gap:10px}}.grupo{{border-left:4px solid var(--oro);padding:8px;margin:12px 0;background:var(--alto)}}
figure{{margin:0;width:{LADO_MINIATURA}px;background:var(--alto);border:1px solid var(--linea)}}
figure.co{{outline:3px solid var(--salvia)}}figure img,.sin{{width:100%;height:{LADO_MINIATURA}px;object-fit:contain;background:#eee;display:block}}
.sin{{display:flex;align-items:center;justify-content:center;color:var(--suave)}}
figcaption{{padding:6px 8px;display:flex;flex-direction:column;gap:2px;font-size:13px}}
figcaption b{{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}}small{{color:var(--suave)}}
.ok{{color:var(--salvia);font-weight:700}}figure.salvada{{outline:3px solid var(--salvia)}}
</style></head><body>
<header><h1>Criba · informe</h1><span id="cuenta">0 marcadas para conservar</span>
<button onclick="descargar()">Descargar decisiones.csv</button></header>
<main>
<p>Nada se ha movido ni borrado. Lo que aparece abajo es lo que se propone <b>apartar</b>; marca
«Conservar» en lo que quieras salvar y descarga <code>decisiones.csv</code> al terminar. En cada grupo,
la foto con borde verde es la que se conserva.</p>
<div class="cifras"><div><b>{datos['ficheros']}</b>ficheros</div><div><b>{datos['conservar']}</b>se conservan ({datos['gb_conservar']} GB)</div>
<div><b>{datos['apartar']}</b>se apartan</div><div><b>{datos['sin_fecha']}</b>sin fecha</div><div><b>{datos['errores']}</b>no se pudieron leer</div></div>
<h2>Por motivo</h2><table>{filas}</table>
{''.join(partes)}
</main>
<script>
const KEY='criba-salvadas';const s=new Set(JSON.parse(localStorage.getItem(KEY)||'[]'));
function pinta(){{document.getElementById('cuenta').textContent=s.size+' marcadas para conservar';}}
document.querySelectorAll('.salvar').forEach(c=>{{c.checked=s.has(c.dataset.rel);c.closest('figure').classList.toggle('salvada',c.checked);
c.addEventListener('change',()=>{{c.checked?s.add(c.dataset.rel):s.delete(c.dataset.rel);c.closest('figure').classList.toggle('salvada',c.checked);
localStorage.setItem(KEY,JSON.stringify([...s]));pinta();}});}});pinta();
function descargar(){{const csv='rel,accion\\n'+[...s].map(r=>'"'+r.replace(/"/g,'""')+'",conservar').join('\\n');
const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([csv],{{type:'text/csv'}}));a.download='decisiones.csv';a.click();}}
</script></body></html>"""
    (salida / "informe.html").write_text(doc, encoding="utf-8")


# --- orquestación ----------------------------------------------------------------

def _clave_cache(f: Ficha) -> str:
    st = os.stat(f.ruta)
    return f"{f.ruta}|{st.st_size}|{int(st.st_mtime)}"


def ejecutar(rutas: list[Path], salida: Path, *, procesos: int | None = None,
             nitidez_min: float = NITIDEZ_MIN, avisar=print,
             progreso: Callable[[float, str], None] | None = None) -> dict:
    """Criba completa. Reanudable: lo ya analizado se guarda en ``salida/cache.jsonl``."""
    def reportar(valor: float, mensaje: str) -> None:
        if progreso:
            progreso(valor, mensaje)

    salida.mkdir(parents=True, exist_ok=True)
    reportar(0.01, "Preparando el Takeout…")
    avisar("Preparando el Takeout…")
    raices = preparar_entrada(rutas, salida / "extraido")
    fichas = listar(raices)
    avisar(f"{len(fichas)} fotos y vídeos encontrados.")
    reportar(0.05, f"{len(fichas)} fotos y vídeos encontrados.")

    cache_path = salida / "cache.jsonl"
    cache: dict[str, dict] = {}
    if cache_path.exists():
        for linea in cache_path.read_text(encoding="utf-8").splitlines():
            if linea.strip():
                d = json.loads(linea)
                cache[d.pop("_clave")] = d
    pendientes, hechas = [], []
    for f in fichas:
        d = cache.get(_clave_cache(f))
        if d:
            hechas.append(Ficha(**{**d, "ruta": f.ruta, "rel": f.rel}))
        else:
            pendientes.append(f)
    avisar(f"{len(hechas)} ya analizados antes; quedan {len(pendientes)}.")

    with open(cache_path, "a", encoding="utf-8") as cache_f, \
            ProcessPoolExecutor(max_workers=procesos) as pool:
        for n, f in enumerate(pool.map(analizar, pendientes, chunksize=16), start=1):
            hechas.append(f)
            d = asdict(f)
            d["_clave"] = _clave_cache(f)
            cache_f.write(json.dumps(d, ensure_ascii=False) + "\n")
            if n % 500 == 0 or n == len(pendientes):
                cache_f.flush()
                avisar(f"Analizados {n} de {len(pendientes)}")
                reportar(0.05 + 0.8 * n / max(len(pendientes), 1),
                         f"Analizando fotos y vídeos: {n} de {len(pendientes)}")

    fichas = sorted(hechas, key=lambda f: f.rel)
    reportar(0.85, "Agrupando resultados…")
    cribar(fichas, nitidez_min)
    escribir_csv(fichas, salida / "criba.csv")
    datos = resumen(fichas)
    (salida / "resumen.json").write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
    reportar(0.9, "Generando el informe con miniaturas…")
    avisar("Generando el informe con miniaturas…")
    escribir_informe(fichas, salida)
    reportar(0.98, "Análisis terminado.")
    return datos
