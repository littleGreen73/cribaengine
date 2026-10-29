"""El almacén de secretos migra las credenciales del nombre antiguo (PhotonLocal) al nuevo (Criba).

Se usa un backend de ``keyring`` en memoria: los tests no tocan el almacén real del sistema.
"""
import keyring
import pytest
from keyring.backend import KeyringBackend
from keyring.errors import PasswordDeleteError

from cribaengine.core.secret_store import KeyringStore


class InMemoryKeyring(KeyringBackend):
    priority = 1

    def __init__(self):
        super().__init__()
        self.data: dict[tuple[str, str], str] = {}

    def get_password(self, service, username):
        return self.data.get((service, username))

    def set_password(self, service, username, password):
        self.data[(service, username)] = password

    def delete_password(self, service, username):
        if (service, username) not in self.data:
            raise PasswordDeleteError(username)
        del self.data[(service, username)]


@pytest.fixture
def backend():
    previous = keyring.get_keyring()
    fake = InMemoryKeyring()
    keyring.set_keyring(fake)
    yield fake
    keyring.set_keyring(previous)


def test_migra_del_nombre_antiguo_al_leer(backend):
    backend.data[("PhotonLocal", "google_token")] = "tok"
    store = KeyringStore()
    assert store.get("google_token") == "tok"
    assert backend.data == {("Criba", "google_token"): "tok"}  # copiado y borrado el antiguo


def test_el_nombre_nuevo_tiene_preferencia(backend):
    backend.data[("PhotonLocal", "x")] = "viejo"
    backend.data[("Criba", "x")] = "nuevo"
    assert KeyringStore().get("x") == "nuevo"


def test_borrar_quita_el_nuevo_y_el_antiguo(backend):
    backend.data[("PhotonLocal", "x")] = "viejo"
    backend.data[("Criba", "x")] = "nuevo"
    KeyringStore().delete("x")
    assert backend.data == {}
    assert KeyringStore().get("x") is None


def test_borrar_lo_que_no_existe_no_falla(backend):
    KeyringStore().delete("nada")
