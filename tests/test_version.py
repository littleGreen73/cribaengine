"""T-007: la versión es la misma en el paquete, en pyproject.toml y en el CHANGELOG."""
import tomllib
from pathlib import Path

from cribaengine import __version__

RAIZ = Path(__file__).resolve().parent.parent


def test_version_igual_en_pyproject_y_en_el_paquete():
    proyecto = tomllib.loads((RAIZ / "pyproject.toml").read_text(encoding="utf-8"))
    assert proyecto["project"]["version"] == __version__


def test_la_version_tiene_entrada_en_el_changelog():
    assert f"## [{__version__}]" in (RAIZ / "CHANGELOG.md").read_text(encoding="utf-8")
