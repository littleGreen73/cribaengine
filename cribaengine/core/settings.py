"""Configuración del motor (SPEC-001, ADR-C06).

Orden de prioridad, de más a menos:

1. Argumentos explícitos (``Settings(token=...)``), que usan los tests.
2. Variables de entorno ``CRIBA_*``. Las opciones anidadas usan ``__``:
   ``CRIBA_UMBRALES__PHASH_DISTANCIA=8``.
3. El fichero ``config.yaml`` (``CRIBA_CONFIG`` o ``<carpeta de datos>/config.yaml``).
4. Los valores por defecto de aquí.

``Settings()`` solo lee el entorno; ``Settings.cargar()`` añade el fichero, valida y traduce
los errores al español con la línea del fichero.
"""
from __future__ import annotations

import logging
import os
import secrets
import sys
from contextvars import ContextVar
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, PrivateAttr, ValidationError
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)

APP_NAME = "Criba"
CONFIG_FILENAME = "config.yaml"


def default_data_dir() -> Path:
    """Carpeta de datos de la app según el sistema (base de datos, logs, configuración)."""
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / APP_NAME
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / APP_NAME


def default_cache_dir() -> Path:
    """Carpeta de caché (staging de Takeout, miniaturas de Drive)."""
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / APP_NAME
    if sys.platform == "win32":
        return default_data_dir() / "Cache"
    return Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / APP_NAME


class ConfigError(ValueError):
    """La configuración no es válida; el mensaje ya está en español y listo para enseñar."""


class Modulos(BaseModel):
    """Módulos pedidos. Que estén activos depende además del extra instalado (T-003)."""

    fotos: bool = True
    documentos: bool = False
    consolidacion: bool = False


class Umbrales(BaseModel):
    """Umbrales por defecto de Criba (SPEC-001 FR-010)."""

    phash_distancia: int = Field(6, ge=0, le=64)
    casi_duplicado: float = Field(0.95, ge=0, le=1)
    radio_gps_m: int = Field(500, ge=0)
    retencion_cuarentena_dias: int = Field(90, ge=1)


# Lo que leyó ``cargar()`` del fichero; lo recoge ``_FuenteYaml`` al construir los ajustes.
_yaml_actual: ContextVar[dict[str, Any] | None] = ContextVar("_yaml_actual", default=None)


class _FuenteYaml(PydanticBaseSettingsSource):
    def get_field_value(self, field, field_name):  # pragma: no cover - no se usa
        return None, field_name, False

    def __call__(self) -> dict[str, Any]:
        return dict(_yaml_actual.get() or {})


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CRIBA_", env_nested_delimiter="__", extra="ignore")

    perfil: Literal["personal", "pro"] = "personal"
    modulos: Modulos = Field(default_factory=Modulos)
    umbrales: Umbrales = Field(default_factory=Umbrales)
    licencia: str | None = Field(None, repr=False)  # en la fase 0, solo la de desarrollo (SPEC-002)
    modo_desarrollo: bool = False
    abrir_navegador: bool = True  # al arrancar, abre la PWA con un enlace de un solo uso
    pwa_dir: Path | None = None   # carpeta de la PWA; por defecto, la hermana ../criba/pwa

    host: str = "127.0.0.1"
    port: int = Field(0, ge=0, le=65535)  # 0 = puerto libre elegido al arrancar
    token: str = Field(default_factory=lambda: secrets.token_urlsafe(32), repr=False)
    data_dir: Path = Field(default_factory=default_data_dir)
    cache_dir: Path = Field(default_factory=default_cache_dir)
    log_level: str = "INFO"

    _avisos: list[str] = PrivateAttr(default_factory=list)

    @classmethod
    def settings_customise_sources(cls, settings_cls, init_settings, env_settings,
                                   dotenv_settings, file_secret_settings):
        return init_settings, env_settings, _FuenteYaml(settings_cls), file_secret_settings

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "criba.db"

    @property
    def avisos(self) -> list[str]:
        """Avisos de la carga (fichero ausente, opciones desconocidas) para el registro."""
        return list(self._avisos)

    def registrar_avisos(self, log: logging.Logger) -> None:
        for aviso in self._avisos:
            log.warning(aviso)

    @classmethod
    def ruta_config(cls) -> Path:
        """``CRIBA_CONFIG`` si está; si no, ``config.yaml`` en la carpeta de datos."""
        if env := os.environ.get("CRIBA_CONFIG"):
            return Path(env)
        data_dir = os.environ.get("CRIBA_DATA_DIR")
        return (Path(data_dir) if data_dir else default_data_dir()) / CONFIG_FILENAME

    @classmethod
    def cargar(cls, ruta: Path | None = None) -> Settings:
        """Lee ``config.yaml`` y el entorno. Lanza ``ConfigError`` si algo no es válido."""
        ruta = Path(ruta) if ruta else cls.ruta_config()
        avisos: list[str] = []
        datos, lineas = _leer_yaml(ruta, avisos)
        datos = _quitar_desconocidas(datos, cls, "", avisos)

        marca = _yaml_actual.set(datos)
        try:
            settings = cls()
        except ValidationError as exc:
            raise ConfigError(_traducir(exc, ruta, lineas)) from None
        finally:
            _yaml_actual.reset(marca)
        settings._avisos = avisos
        return settings


# ---------------------------------------------------------------------------- lectura del fichero

def _leer_yaml(ruta: Path, avisos: list[str]) -> tuple[dict[str, Any], dict[str, int]]:
    if not ruta.is_file():
        avisos.append(f"No hay fichero de configuración ({ruta}): se usa la de por defecto "
                      "(perfil personal con el módulo fotos).")
        return {}, {}
    texto = ruta.read_text(encoding="utf-8")
    try:
        datos = yaml.safe_load(texto)
        nodo = yaml.compose(texto)
    except yaml.YAMLError as exc:
        donde = ""
        if mark := getattr(exc, "problem_mark", None):
            donde = f", línea {mark.line + 1}, columna {mark.column + 1}"
        problema = getattr(exc, "problem", None) or str(exc)
        raise ConfigError(f"{ruta.name}{donde}: el fichero no es YAML válido ({problema}). "
                          "Revisa la sangría, los dos puntos tras cada opción y que corchetes "
                          "y comillas estén cerrados.") from None
    if datos is None:
        return {}, {}
    if not isinstance(datos, dict):
        raise ConfigError(f"{ruta.name}, línea 1: se esperaba una lista de opciones con la forma "
                          "«opción: valor», no una lista ni un valor suelto.")
    lineas: dict[str, int] = {}
    _anotar_lineas(nodo, "", lineas)
    return datos, lineas


def _anotar_lineas(nodo, prefijo: str, lineas: dict[str, int]) -> None:
    if not isinstance(nodo, yaml.MappingNode):
        return
    for clave, valor in nodo.value:
        ruta = f"{prefijo}{clave.value}"
        lineas[ruta] = clave.start_mark.line + 1
        _anotar_lineas(valor, ruta + ".", lineas)


def _quitar_desconocidas(datos: dict[str, Any], modelo: type[BaseModel], prefijo: str,
                         avisos: list[str]) -> dict[str, Any]:
    limpio: dict[str, Any] = {}
    for clave, valor in datos.items():
        nombre = f"{prefijo}{clave}"
        campo = modelo.model_fields.get(str(clave))
        if campo is None:
            avisos.append(f"Opción desconocida en la configuración: «{nombre}». Se ignora.")
            continue
        sub = campo.annotation
        if isinstance(valor, dict) and isinstance(sub, type) and issubclass(sub, BaseModel):
            valor = _quitar_desconocidas(valor, sub, nombre + ".", avisos)
        limpio[clave] = valor
    return limpio


# -------------------------------------------------------------------------- errores en español

def _esperado(err: dict) -> str:
    tipo, ctx = err["type"], err.get("ctx") or {}
    if tipo == "greater_than_equal":
        return f"debe ser mayor o igual que {ctx['ge']}"
    if tipo == "less_than_equal":
        return f"debe ser menor o igual que {ctx['le']}"
    if tipo == "greater_than":
        return f"debe ser mayor que {ctx['gt']}"
    if tipo == "less_than":
        return f"debe ser menor que {ctx['lt']}"
    if tipo == "literal_error":
        return "valores válidos: " + str(ctx.get("expected", "")).replace(" or ", " o ")
    if tipo in ("int_parsing", "int_type", "int_from_float"):
        return "debe ser un número entero"
    if tipo in ("float_parsing", "float_type"):
        return "debe ser un número (con punto decimal: 0.95)"
    if tipo in ("bool_parsing", "bool_type"):
        return "debe ser true o false"
    if tipo in ("model_type", "dict_type", "model_attributes_type"):
        return "debe ser un grupo de opciones con la forma «opción: valor»"
    if tipo in ("string_type",):
        return "debe ser un texto"
    return "valor no válido"


def _traducir(exc: ValidationError, ruta: Path, lineas: dict[str, int]) -> str:
    partes = []
    for err in exc.errors():
        opcion = ".".join(str(p) for p in err["loc"])
        variable = "CRIBA_" + "__".join(str(p) for p in err["loc"]).upper()
        if variable in os.environ:
            origen = f"variable {variable}"
        elif opcion in lineas:
            origen = f"{ruta.name}, línea {lineas[opcion]}"
        else:
            origen = ruta.name
        valor = err.get("input")
        partes.append(f"  · {opcion} = {valor!s} ({origen}): {_esperado(err)}")
    return "La configuración no es válida:\n" + "\n".join(partes)
