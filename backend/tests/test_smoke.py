"""Prueba mínima del entorno (T-007): el paquete se importa con el Python del proyecto."""
import sys

import photonlocal


def test_paquete_importable():
    assert photonlocal.__name__ == "photonlocal"


def test_python_del_proyecto():
    assert sys.version_info[:2] == (3, 12)
