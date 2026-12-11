"""T-004 · SPEC-001 FR-008 y SC-001: el ejemplo trae todas las opciones y arranca tal cual."""
from pathlib import Path

import yaml

from cribaengine.core.settings import Modulos, Settings, Umbrales

EJEMPLO = Path(__file__).resolve().parent.parent / "config.example.yaml"


def test_el_ejemplo_carga_sin_errores_ni_avisos():
    s = Settings.cargar(EJEMPLO)
    assert s.avisos == []
    assert s.perfil == "personal"


def test_el_ejemplo_lleva_los_valores_por_defecto():
    s = Settings.cargar(EJEMPLO)
    assert s.modulos == Modulos()
    assert s.umbrales == Umbrales()


def test_todas_las_opciones_aparecen_en_el_ejemplo():
    texto = EJEMPLO.read_text(encoding="utf-8")
    opciones = set(Settings.model_fields) - {"token"}
    opciones |= {f"  {k}:" for k in Modulos.model_fields} | {f"  {k}:" for k in Umbrales.model_fields}
    for opcion in opciones:
        assert opcion in texto, f"falta «{opcion}» en config.example.yaml"


def test_cada_opcion_tiene_su_explicacion():
    lineas = EJEMPLO.read_text(encoding="utf-8").splitlines()
    for i, linea in enumerate(lineas):
        es_opcion = linea.strip() and not linea.lstrip().startswith("#")
        if es_opcion:
            assert lineas[i - 1].lstrip().startswith("#"), f"«{linea}» sin comentario encima"


def test_sin_secretos():
    datos = yaml.safe_load(EJEMPLO.read_text(encoding="utf-8"))
    assert "token" not in datos
    texto = EJEMPLO.read_text(encoding="utf-8").lower()
    for clave in ("client_secret", "password", "contraseña", "refresh_token", "api_key"):
        assert clave not in texto
