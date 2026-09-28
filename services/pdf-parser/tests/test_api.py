from __future__ import annotations

import io
import sys
from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient

SERVICE_ROOT = Path(__file__).resolve().parents[1]
# Ensure we import services/pdf-parser/app, not root jsm-be/app
if "app" in sys.modules and (
    sys.modules["app"].__file__ is None
    or not sys.modules["app"].__file__.startswith(str(SERVICE_ROOT))
):
    for mod in list(sys.modules.keys()):
        if mod == "app" or mod.startswith("app."):
            del sys.modules[mod]

if str(SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVICE_ROOT))

from app.main import app  # noqa: E402


@pytest.fixture
def client():
    return TestClient(app)


def create_sample_pdf_bytes(
    title: str = "Test Title", body: str = "This is a test paragraph."
) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 72), f"# {title}\n\n{body}")
    buf = io.BytesIO()
    doc.save(buf)
    doc.close()
    return buf.getvalue()


def test_health_check(client):
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["service"] == "pdf-parser"


def test_parse_invalid_file_extension(client):
    response = client.post(
        "/parse",
        files={"file": ("test.txt", b"plain text", "text/plain")},
    )
    assert response.status_code == 400
    assert "not a valid PDF document" in response.json()["detail"]


def test_parse_empty_pdf(client):
    response = client.post(
        "/parse",
        files={"file": ("empty.pdf", b"", "application/pdf")},
    )
    assert response.status_code == 400
    assert "empty" in response.json()["detail"].lower()


def test_parse_valid_pdf_lifecycle(client):
    pdf_bytes = create_sample_pdf_bytes(
        title="Academic Research Paper", body="We present a novel neural architecture."
    )
    response = client.post(
        "/parse",
        files={"file": ("paper.pdf", pdf_bytes, "application/pdf")},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["filename"] == "paper.pdf"
    assert "markdown" in data
    assert len(data["pages"]) >= 1
    assert data["metadata"]["page_count"] >= 1
    assert "Academic Research Paper" in data["markdown"]
    assert "neural architecture" in data["markdown"]
