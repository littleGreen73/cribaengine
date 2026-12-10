"""Línea de comandos de CribaEngine.

``python -m cribaengine serve``                   arranca el backend local
``python -m cribaengine google client <json>``    importa el cliente OAuth al almacén seguro
``python -m cribaengine google connect``          abre el navegador para conectar la cuenta
``python -m cribaengine google status``           muestra la cuenta conectada
``python -m cribaengine google disconnect``       revoca y borra la conexión
``python -m cribaengine google quota``            espacio usado en la cuenta (solo lectura)
``python -m cribaengine google folders [id]``     carpetas de Mi unidad o de una carpeta (solo lectura)
"""
import argparse
import sys
from pathlib import Path

from cribaengine import __version__


def _google_auth():
    from cribaengine.core.db import Database
    from cribaengine.core.repositories import SettingsRepository
    from cribaengine.core.secret_store import KeyringStore
    from cribaengine.core.settings import Settings
    from cribaengine.sources.google_auth import GoogleAuth

    db = Database(Settings.cargar().db_path)
    db.migrate()
    return GoogleAuth(KeyringStore(), SettingsRepository(db))


def main() -> int:
    parser = argparse.ArgumentParser(prog="cribaengine")
    parser.add_argument("--version", action="version", version=f"cribaengine {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("serve", help="Arranca el servidor local en 127.0.0.1")
    google = sub.add_parser("google", help="Cuenta de Google").add_subparsers(dest="action", required=True)
    google.add_parser("client", help="Importa el JSON del cliente OAuth").add_argument("path", type=Path)
    google.add_parser("connect", help="Conecta la cuenta (abre el navegador)")
    google.add_parser("status", help="Muestra la cuenta conectada")
    google.add_parser("disconnect", help="Revoca y borra la conexión")
    google.add_parser("quota", help="Espacio usado en la cuenta de Google")
    google.add_parser("folders", help="Carpetas de Drive").add_argument("parent", nargs="?", default="root")
    args = parser.parse_args()

    if args.command == "serve":
        from cribaengine.core.settings import ConfigError, Settings
        from cribaengine.server import serve
        try:
            settings = Settings.cargar()
        except ConfigError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2
        serve(settings)
        return 0

    from cribaengine.sources.google_auth import NotConnected
    auth = _google_auth()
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
                gb = lambda n: f"{n / 1024 ** 3:.2f} GB"  # noqa: E731
                print(f"Usado: {gb(q.usage)} de {gb(q.limit) if q.limit else 'sin límite'} · "
                      f"en Drive: {gb(q.usage_in_drive)} · en la papelera: {gb(q.usage_in_trash)}")
            else:
                folders = client.folders(args.parent)
                print(f"{len(folders)} carpetas en {args.parent}:")
                for f in folders:
                    print(f"  {f.name}  ({f.id})")
            return 0
        status = auth.status()
        if args.action == "status":
            if status.connected:
                auth.credentials()  # comprueba que la sesión sigue siendo válida
            print(f"Cliente OAuth: {'sí' if status.client_configured else 'no'} · "
                  f"Conectado: {'sí, ' + str(status.email) if status.connected else 'no'}")
    except (ValueError, NotConnected) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
