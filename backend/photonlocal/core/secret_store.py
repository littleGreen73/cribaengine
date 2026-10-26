"""Secretos de la app (RNF-05, ADR-11): nunca en ficheros ni en la base de datos.

``KeyringStore`` usa el almacén seguro del sistema: el Llavero en macOS y el Administrador de
credenciales en Windows. ``MemoryStore`` es para los tests.
"""
from typing import Protocol

import keyring
from keyring.errors import PasswordDeleteError

SERVICE = "PhotonLocal"


class SecretStore(Protocol):
    def get(self, name: str) -> str | None: ...
    def set(self, name: str, value: str) -> None: ...
    def delete(self, name: str) -> None: ...


class KeyringStore:
    def __init__(self, service: str = SERVICE):
        self.service = service

    def get(self, name: str) -> str | None:
        return keyring.get_password(self.service, name)

    def set(self, name: str, value: str) -> None:
        keyring.set_password(self.service, name, value)

    def delete(self, name: str) -> None:
        try:
            keyring.delete_password(self.service, name)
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
