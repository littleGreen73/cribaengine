"""Secretos de la app (principio VIII): nunca en ficheros ni en la base de datos.

``KeyringStore`` usa el almacén seguro del sistema: el Llavero en macOS y el Administrador de
credenciales en Windows. ``MemoryStore`` es para los tests.

Hasta el 29/10/2026 el servicio se llamaba ``PhotonLocal``. Al leer una credencial que solo existe
con el nombre antiguo, se copia al nuevo (``Criba``) y se borra la antigua, para que desconectar
no la deje resucitar.
"""
from typing import Protocol

import keyring
from keyring.errors import PasswordDeleteError

SERVICE = "Criba"
LEGACY_SERVICES = ("PhotonLocal",)


class SecretStore(Protocol):
    def get(self, name: str) -> str | None: ...
    def set(self, name: str, value: str) -> None: ...
    def delete(self, name: str) -> None: ...


class KeyringStore:
    def __init__(self, service: str = SERVICE, legacy_services: tuple[str, ...] = LEGACY_SERVICES):
        self.service = service
        self.legacy_services = legacy_services

    def get(self, name: str) -> str | None:
        value = keyring.get_password(self.service, name)
        if value is not None:
            return value
        for legacy in self.legacy_services:
            value = keyring.get_password(legacy, name)
            if value is not None:
                keyring.set_password(self.service, name, value)
                _delete(legacy, name)
                return value
        return None

    def set(self, name: str, value: str) -> None:
        keyring.set_password(self.service, name, value)

    def delete(self, name: str) -> None:
        for service in (self.service, *self.legacy_services):
            _delete(service, name)


def _delete(service: str, name: str) -> None:
    try:
        keyring.delete_password(service, name)
    except PasswordDeleteError:
        pass  # no existía


class MemoryStore:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    def get(self, name: str) -> str | None:
        return self.values.get(name)

    def set(self, name: str, value: str) -> None:
        self.values[name] = value

    def delete(self, name: str) -> None:
        self.values.pop(name, None)
