"""Comando ``criba`` (SPEC-004). También como ``python -m cribaengine``.

Los comandos hablan con el motor directamente (base de datos y almacén seguro del equipo); no
necesitan el servidor arrancado, salvo ``criba abrir``.

``criba serve``                    arranca el motor (API local y, desde T-011, la PWA)
``criba estado [--json]``          versión, edición, módulos, datos, Google, catálogo y trabajos
``criba indexar <ruta>…``          indexa uno o varios ZIP de Takeout o carpetas descomprimidas
``criba indexar drive [carpeta]``  lista las fotos de una carpeta de Drive sin descargarlas
``criba buscar <texto>``           reservado: la búsqueda llega en la fase 2
``criba abrir``                    abre la PWA en el navegador con un enlace de un solo uso
``criba google …``                 client, connect, status, disconnect, quota, folders
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any

from cribaengine import __version__

SALIDA_ERROR = 1
SALIDA_CONFIG = 2


def _err(msg: str) -> None:
    print(f"Error: {msg}", file=sys.stderr)


# ------------------------------------------------------------------------------ motor local

@dataclass
class Motor:
    """Las piezas del motor que usan los comandos, sin servidor."""

    settings: Any
    db: Any
    google: Any
    media: Any
    jobs_repo: Any

    @classmethod
    def abrir(cls, secrets=None) -> Motor:
        from cribaengine.core.db import Database
        from cribaengine.core.repositories import JobRepository, MediaRepository, SettingsRepository
        from cribaengine.core.secret_store import KeyringStore
        from cribaengine.core.settings import Settings
        from cribaengine.sources.google_auth import GoogleAuth

        settings = Settings.cargar()
        db = Database(settings.db_path)
        db.migrate()
        return cls(settings, db, GoogleAuth(secrets or KeyringStore(), SettingsRepository(db)),
                   MediaRepository(db), JobRepository(db))


# ------------------------------------------------------------------------------- criba estado

def recoger_estado(motor: Motor) -> dict:
    from cribaengine.core.licencia import edicion, verificar
    from cribaengine.core.models import JobStatus, Source
    from cribaengine.core.modulos import estado_modulos
    from cribaengine.sources.google_auth import NotConnected

    s = motor.settings
    licencia = verificar(s)
    ed = edicion(s, licencia)
    g = motor.google.status()
    sesion = None
    if g.connected:
        try:
            motor.google.credentials()
            sesion = "válida"
        except NotConnected as exc:
            sesion = f"caducada ({exc}). Reconecta con «criba google connect»"
        except Exception as exc:  # sin conexión u otro fallo de red: no se puede comprobar
            sesion = f"no se pudo comprobar ({type(exc).__name__})"
    elementos = {src.value: motor.media.count(source=src) for src in Source}
    en_curso = [j for j in motor.jobs_repo.list(200) if j.status in (JobStatus.PENDING, JobStatus.RUNNING)]
    return {
        "version": __version__,
        "edicion": ed,
        "perfil": s.perfil,
        "licencia": licencia.estado,
        "modulos": [m.como_dict() for m in estado_modulos(s, edicion=ed)],
        "carpeta_datos": str(s.data_dir),
        "google": {"cliente_configurado": g.client_configured, "conectado": g.connected,
                   "correo": g.email, "sesion": sesion},
        "elementos": {**elementos, "total": sum(elementos.values())},
        "trabajos_en_curso": [{"id": j.id, "tipo": j.type, "avance": j.progress} for j in en_curso],
    }


def imprimir_estado(e: dict) -> None:
    print(f"CribaEngine {e['version']} · edición {e['edicion']} (perfil {e['perfil']}, licencia: "
          f"{e['licencia'].replace('_', ' ')})")
    print("Módulos:")
    for m in e["modulos"]:
        print(f"  {m['nombre']:<14} {'activo' if m['activo'] else 'no disponible: ' + m['motivo']}")
    print(f"Carpeta de datos: {e['carpeta_datos']}")
    g = e["google"]
    if g["conectado"]:
        print(f"Google: {g['correo'] or 'conectado'} · sesión {g['sesion']}")
    else:
        print("Google: sin conectar" + ("" if g["cliente_configurado"] else " (falta el cliente OAuth)"))
    el = e["elementos"]
    detalle = ", ".join(f"{k} {v}" for k, v in el.items() if k != "total")
    print(f"Catálogo: {el['total']} elementos ({detalle})")
    print(f"Trabajos en curso: {len(e['trabajos_en_curso'])}")
    for t in e["trabajos_en_curso"]:
        print(f"  {t['tipo']} {t['id'][:8]} · {t['avance']:.0%}")


# ------------------------------------------------------------------------------ criba indexar

def indexar(motor: Motor, tipo: str, params: dict, salida=None) -> int:
    """Lanza la ingesta como trabajo, enseña el avance y el resumen. Ctrl+C la cancela."""
    salida = salida or sys.stdout
    from cribaengine.core.jobs import JobManager
    from cribaengine.core.models import JobStatus
    from cribaengine.sources import drive, takeout
    from cribaengine.sources.drive import DriveClient

    manager = JobManager(motor.jobs_repo)
    manager.register("ingest_takeout", partial(takeout.ingest, media=motor.media,
                                               staging_root=motor.settings.cache_dir / "staging"))
    manager.register("ingest_drive", partial(drive.ingest, media=motor.media,
                                             client_factory=lambda: DriveClient(motor.google.session())))
    job = manager.submit(tipo, params)
    ultimo = ""
    try:
        while not (job := manager.get(job.id)).status.finished:
            linea = f"{job.progress:6.1%}  {job.message or ''}"
            if linea != ultimo:
                print(f"\r{linea:<90}", end="", file=salida, flush=True)
                ultimo = linea
            time.sleep(0.2)
    except KeyboardInterrupt:
        print("\nCancelando… lo indexado hasta ahora queda guardado.", file=salida)
        manager.cancel(job.id)
        job = manager.wait(job.id, timeout=60)
    finally:
        manager.shutdown()
    print(file=salida)
    if job.status is JobStatus.DONE:
        r = job.result or {}
        print("Terminado. " + ", ".join(f"{k}: {v}" for k, v in r.items() if not isinstance(v, dict)), file=salida)
        for k, v in r.items():
            if isinstance(v, dict):
                print(f"  {k}: " + ", ".join(f"{a} {b}" for a, b in v.items()), file=salida)
        return 0
    if job.status is JobStatus.CANCELLED:
        print("Cancelado.", file=salida)
        return SALIDA_ERROR
    _err(job.error or "el trabajo ha fallado")
    return SALIDA_ERROR


# -------------------------------------------------------------------------------- criba abrir

def abrir(settings) -> int:
    """Abre la PWA con un enlace de un solo uso (SPEC-004 FR-010). Lee ``motor.json`` (ADR-C04)."""
    import urllib.error
    import urllib.request
    import webbrowser

    from cribaengine.core.acceso import leer_motor_json

    motor = leer_motor_json(settings.data_dir)
    if not motor:
        _err("el motor no está arrancado. Arráncalo con «criba serve» (se abrirá el navegador solo).")
        return SALIDA_ERROR
    peticion = urllib.request.Request(f"http://127.0.0.1:{motor['puerto']}/api/v1/acceso/enlace", method="POST",
                                      headers={"Authorization": f"Bearer {motor['token']}"})
    try:
        with urllib.request.urlopen(peticion, timeout=5) as r:
            url = json.loads(r.read())["url"]
    except (urllib.error.URLError, OSError, ValueError, KeyError):
        _err("el motor no responde. Si se cerró mal, vuelve a arrancarlo con «criba serve».")
        return SALIDA_ERROR
    print("Abriendo Criba en el navegador…")
    if not webbrowser.open(url):
        print(f"No se pudo abrir el navegador. Abre este enlace (vale una vez, 5 minutos): {url}")
    return 0


# ------------------------------------------------------------------------------- criba google

def google(args, motor: Motor) -> int:
    from cribaengine.sources.google_auth import NotConnected

    auth = motor.google
    try:
        if args.action == "client":
            print(f"Cliente OAuth importado: {auth.import_client_secret(args.path)}")
            print("Ya puedes borrar el fichero JSON: queda guardado en el almacén seguro del sistema.")
        elif args.action == "connect":
            print("Se abrirá el navegador para autorizar a Criba (5 minutos como máximo)…")
            status = auth.connect()
            print(f"Conectado: {status.email} ({status.name})")
        elif args.action == "disconnect":
            auth.disconnect()
            print("Cuenta de Google desconectada.")
        elif args.action in ("quota", "folders"):
            from cribaengine.sources.drive import DriveClient
            client = DriveClient(auth.session())
            if args.action == "quota":
                q = client.quota()

                def gb(n: int) -> str:
                    return f"{n / 1024 ** 3:.2f} GB"

                print(f"Usado: {gb(q.usage)} de {gb(q.limit) if q.limit else 'sin límite'} · "
                      f"en Drive: {gb(q.usage_in_drive)} · en la papelera: {gb(q.usage_in_trash)}")
            else:
                folders = client.folders(args.parent)
                print(f"{len(folders)} carpetas en {args.parent}:")
                for f in folders:
                    print(f"  {f.name}  ({f.id})")
        else:  # status
            status = auth.status()
            if status.connected:
                auth.credentials()  # comprueba que la sesión sigue siendo válida
            print(f"Cliente OAuth: {'sí' if status.client_configured else 'no'} · "
                  f"Conectado: {'sí, ' + str(status.email) if status.connected else 'no'}")
    except (ValueError, NotConnected) as exc:
        _err(str(exc))
        return SALIDA_ERROR
    return 0


# ----------------------------------------------------------------------------------- main

def cribar(args) -> int:
    """Criba de un Takeout (``cribaengine.photos.criba``): propone qué apartar, no borra nada."""
    try:
        from cribaengine.photos.criba import NITIDEZ_MIN, ejecutar
    except ImportError as exc:
        _err(f"falta el extra de fotos: uv sync --extra fotos ({exc})")
        return SALIDA_ERROR
    faltan = [str(r) for r in args.rutas if not r.exists()]
    if faltan:
        _err(f"no existe: {', '.join(faltan)}")
        return SALIDA_ERROR
    datos = ejecutar(args.rutas, args.salida, procesos=args.procesos,
                     nitidez_min=args.nitidez_min if args.nitidez_min is not None else NITIDEZ_MIN)
    print(f"Listo: {datos['conservar']} se conservan y {datos['apartar']} se apartan "
          f"de {datos['ficheros']}. Abre {args.salida / 'informe.html'}")
    return 0


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="criba", description="Motor local de Criba.")
    p.add_argument("--version", action="version", version=f"criba {__version__}")
    sub = p.add_subparsers(dest="command", required=True, metavar="comando")
    sub.add_parser("serve", help="Arranca el motor en 127.0.0.1")
    estado = sub.add_parser("estado", help="Estado del motor")
    estado.add_argument("--json", action="store_true", help="Salida en JSON, para un parte de soporte")
    idx = sub.add_parser("indexar", help="Indexa un Takeout (ZIP o carpeta) o «drive [carpeta]»")
    idx.add_argument("rutas", nargs="+", metavar="ruta")
    buscar = sub.add_parser("buscar", help="Busca fotos por su contenido (fase 2)")
    buscar.add_argument("texto", nargs="+")
    sub.add_parser("abrir", help="Abre la app en el navegador")
    cribar = sub.add_parser("cribar", help="Propone qué fotos apartar de un Takeout (no borra nada)")
    cribar.add_argument("rutas", nargs="+", type=Path, help="Carpetas o ZIP de Google Takeout")
    cribar.add_argument("--salida", type=Path, required=True, help="Carpeta para el informe y el CSV")
    cribar.add_argument("--procesos", type=int, default=None,
                        help="Procesos en paralelo (por defecto, todos los núcleos)")
    cribar.add_argument("--nitidez-min", type=float, default=None, help="Umbral de foto borrosa (40 por defecto)")
    google_p = sub.add_parser("google", help="Cuenta de Google").add_subparsers(dest="action", required=True)
    google_p.add_parser("client", help="Importa el JSON del cliente OAuth").add_argument("path", type=Path)
    google_p.add_parser("connect", help="Conecta la cuenta (abre el navegador)")
    google_p.add_parser("status", help="Muestra la cuenta conectada")
    google_p.add_parser("disconnect", help="Revoca y borra la conexión")
    google_p.add_parser("quota", help="Espacio usado en la cuenta de Google")
    google_p.add_parser("folders", help="Carpetas de Drive").add_argument("parent", nargs="?", default="root")
    return p


def main(argv: list[str] | None = None, secrets=None) -> int:
    from cribaengine.core.settings import ConfigError

    args = parser().parse_args(argv)

    if args.command == "buscar":
        print("La búsqueda llega en una versión posterior (fase 2 de Criba).")
        return 0

    if args.command == "cribar":
        return cribar(args)

    try:
        if args.command in ("serve", "abrir"):
            from cribaengine.core.settings import Settings
            settings = Settings.cargar()
            if args.command == "abrir":
                return abrir(settings)
            from cribaengine.server import serve
            serve(settings)
            return 0
        motor = Motor.abrir(secrets)
    except ConfigError as exc:
        _err(str(exc))
        return SALIDA_CONFIG

    if args.command == "estado":
        datos = recoger_estado(motor)
        if args.json:
            print(json.dumps(datos, ensure_ascii=False, indent=2))
        else:
            imprimir_estado(datos)
        return 0

    if args.command == "indexar":
        if args.rutas[0].lower() == "drive":
            if not motor.google.status().connected:
                _err("no hay ninguna cuenta de Google conectada. Conéctala con «criba google connect».")
                return SALIDA_ERROR
            carpetas = args.rutas[1:] or ["root"]
            return indexar(motor, "ingest_drive", {"folder_ids": carpetas, "recursive": True})
        faltan = [r for r in args.rutas if not Path(r).exists()]
        if faltan:
            _err(f"no existe: {', '.join(faltan)}")
            return SALIDA_ERROR
        return indexar(motor, "ingest_takeout", {"paths": args.rutas})

    return google(args, motor)


if __name__ == "__main__":
    sys.exit(main())
