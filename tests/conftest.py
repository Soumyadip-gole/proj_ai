import os

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client(monkeypatch):
    if not os.getenv("TEST_DATABASE_URL"):
        pytest.skip("requires seeded test PostgreSQL")
    monkeypatch.setenv("DATABASE_URL", os.environ["TEST_DATABASE_URL"])
    with TestClient(app) as test_client:
        yield test_client
