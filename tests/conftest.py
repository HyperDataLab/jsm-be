"""
Pytest configuration and shared fixtures for testing.
"""

from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.mock_firestore import MockFirestoreClient


@pytest.fixture(scope="session")
def global_mock_firestore():
    return MockFirestoreClient()


@pytest.fixture(autouse=True)
def mock_firestore(global_mock_firestore):
    global_mock_firestore.clear()
    from unittest.mock import patch

    with (
        patch("app.core.firebase.get_firestore_client", return_value=global_mock_firestore),
        patch("app.db.repositories.base.get_firestore_client", return_value=global_mock_firestore),
    ):
        yield global_mock_firestore


@pytest.fixture
def client() -> Generator[TestClient, None, None]:
    app = create_app()

    with TestClient(app) as test_client:
        yield test_client
