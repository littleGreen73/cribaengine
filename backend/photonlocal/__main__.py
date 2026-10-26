"""``python -m photonlocal serve``: arranca el backend local."""
import argparse

from photonlocal import __version__


def main() -> None:
    parser = argparse.ArgumentParser(prog="photonlocal")
    parser.add_argument("--version", action="version", version=f"photonlocal {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("serve", help="Arranca el servidor local en 127.0.0.1")
    args = parser.parse_args()

    if args.command == "serve":
        from photonlocal.server import serve
        serve()


if __name__ == "__main__":
    main()
