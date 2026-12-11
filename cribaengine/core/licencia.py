"""Licencia y edición (SPEC-002, ADR-C07).

``verificar()`` es el **único** punto que decide si hay licencia válida (FR-006). En la fase 0
solo reconoce la licencia de desarrollo, que da la edición ``pro`` únicamente con el modo
desarrollo activado (``CRIBA_MODO_DESARROLLO=1`` + ``CRIBA_LICENCIA=desarrollo-pro``). En la
fase 4 se cambia por la verificación de una clave firmada con Ed25519 sin tocar nada más.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Literal

from cribaengine.core.settings import Settings

Edicion = Literal["local", "pro"]
LICENCIA_DESARROLLO = "desarrollo-pro"


@dataclass(frozen=True)
class Licencia:
    estado: Literal["sin_licencia", "valida", "no_valida"]
    edicion: Edicion | None = None  # la que concede, si es válida
    titular: str | None = None
    caduca_en: str | None = None
    motivo: str | None = None       # por qué no vale, si no vale

    @property
    def valida(self) -> bool:
        return self.estado == "valida"

    def como_dict(self) -> dict:
        return asdict(self)


def verificar(settings: Settings) -> Licencia:
    clave = (settings.licencia or "").strip()
    if not clave:
        return Licencia("sin_licencia")
    if clave == LICENCIA_DESARROLLO:
        if settings.modo_desarrollo:
            return Licencia("valida", edicion="pro", titular="Desarrollo")
        return Licencia("no_valida", motivo="la licencia de desarrollo solo vale con el modo desarrollo activado")
    return Licencia("no_valida", motivo="formato de licencia no reconocido")


def edicion(settings: Settings, licencia: Licencia) -> Edicion:
    """``pro`` solo con perfil ``pro`` y licencia Pro válida; si no, ``local`` (FR-002)."""
    if settings.perfil == "pro" and licencia.valida and licencia.edicion == "pro":
        return "pro"
    return "local"
