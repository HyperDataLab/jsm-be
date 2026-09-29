"""
Pytest configuration and shared fixtures for testing.
"""

from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from app.db import postgres
from app.main import create_app


@pytest.fixture(autouse=True)
def isolated_database(monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    """Give each test a clean in-memory database without requiring PostgreSQL."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    monkeypatch.setattr(postgres, "get_engine", lambda: engine)
    postgres.init_database()
    try:
        yield
    finally:
        postgres.Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture
def client() -> Generator[TestClient, None, None]:
    app = create_app()

    with TestClient(app) as test_client:
        yield test_client
