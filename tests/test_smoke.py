"""Prueba mínima del entorno (T-007): el paquete se importa con el Python del proyecto."""
import sys

import cribaengine


def test_paquete_importable():
    assert cribaengine.__name__ == "cribaengine"


def test_python_del_proyecto():
    assert sys.version_info[:2] == (3, 11)  # Criba fija Python 3.11 (DEC-02, decisión 6)
