import pytest
from fastapi.testclient import TestClient

from photonlocal.api.app import create_app
from photonlocal.core.settings import Settings

TOKEN = "token-de-prueba"


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(token=TOKEN, data_dir=tmp_path / "data", cache_dir=tmp_path / "cache")


@pytest.fixture
def client(settings) -> TestClient:
    return TestClient(create_app(settings))
