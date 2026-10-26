import pytest
from fastapi.testclient import TestClient

from photonlocal.api.app import create_app
from photonlocal.core.secret_store import MemoryStore
from photonlocal.core.settings import Settings

TOKEN = "token-de-prueba"


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(token=TOKEN, data_dir=tmp_path / "data", cache_dir=tmp_path / "cache")


@pytest.fixture
def secrets() -> MemoryStore:
    """Los tests nunca tocan el Llavero ni el Administrador de credenciales reales."""
    return MemoryStore()


@pytest.fixture
def client(settings, secrets) -> TestClient:
    return TestClient(create_app(settings, secrets))
