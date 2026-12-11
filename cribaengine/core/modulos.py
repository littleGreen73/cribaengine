"""Módulos del motor (SPEC-001 FR-003…FR-005, ADR-C06).

Un módulo está **activo** solo si está pedido en la configuración **y** su extra de instalación
está instalado. Lo segundo se comprueba buscando sus librerías, sin importarlas (rápido y sin
efectos). Los módulos no activos no registran rutas en la API.

Los módulos de CribaPro (documentos y consolidación) necesitan además la edición ``pro``
(SPEC-002); si no, quedan con el motivo «no incluido en la licencia».
"""
from __future__ import annotations

import importlib.util
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from cribaengine.core.settings import Settings


@dataclass(frozen=True)
class DefModulo:
    nombre: str
    extra: str               # extra de instalación: cribaengine[<extra>]
    librerias: tuple[str, ...]  # nombres de importación que deben existir
    solo_pro: bool = False


MODULOS: dict[str, DefModulo] = {
    "fotos": DefModulo("fotos", "fotos", ("PIL", "pillow_heif", "imagehash", "numpy")),
    "documentos": DefModulo("documentos", "documentos", ("pypdfium2",), solo_pro=True),
    # La consolidación trabaja sobre documentos: usa el mismo extra.
    "consolidacion": DefModulo("consolidacion", "documentos", ("pypdfium2",), solo_pro=True),
}

NO_PEDIDO = "no pedido en la configuración"
NO_LICENCIA = "no incluido en la licencia"


@dataclass(frozen=True)
class EstadoModulo:
    nombre: str
    pedido: bool
    instalado: bool
    activo: bool
    motivo: str | None = None  # por qué no está activo

    def como_dict(self) -> dict:
        return {"nombre": self.nombre, "pedido": self.pedido, "instalado": self.instalado,
                "activo": self.activo, "motivo": self.motivo}


def librerias_instaladas(librerias: Iterable[str]) -> bool:
    for lib in librerias:
        try:
            if importlib.util.find_spec(lib) is None:
                return False
        except (ImportError, ValueError):
            return False
    return True


def estado_modulos(settings: Settings,
                   instalado: Callable[[Iterable[str]], bool] = librerias_instaladas,
                   edicion: str = "local",
                   ) -> list[EstadoModulo]:
    pedidos = settings.modulos.model_dump()
    estados = []
    for nombre, defi in MODULOS.items():
        pedido = bool(pedidos.get(nombre, False))
        esta = instalado(defi.librerias)
        if not pedido:
            motivo = NO_PEDIDO
        elif defi.solo_pro and edicion != "pro":
            motivo = NO_LICENCIA
        elif not esta:
            motivo = f"no instalado: falta instalar cribaengine[{defi.extra}]"
        else:
            motivo = None
        estados.append(EstadoModulo(nombre, pedido, esta, motivo is None, motivo))
    return estados


def activos(estados: Iterable[EstadoModulo]) -> set[str]:
    return {e.nombre for e in estados if e.activo}
