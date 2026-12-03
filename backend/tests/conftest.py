"""Configuración común de tests: entorno sintético, sin red ni base real."""

import os

# Valores sintéticos solo para tests (no son secretos reales). Se fijan antes de importar la app.
os.environ["SECRET_KEY"] = "test-" + "x" * 40
os.environ["DATABASE_URL"] = "postgresql+psycopg://aima_test:clave_de_test@127.0.0.1:1/aima_test"
os.environ["OLLAMA_URL"] = "http://ollama-test:11434"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.config import get_settings  # noqa: E402


@pytest.fixture(autouse=True)
def _settings_limpios():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def client():
    from app.main import app

    with TestClient(app, raise_server_exceptions=False) as c:
        yield c
