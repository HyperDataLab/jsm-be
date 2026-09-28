from __future__ import annotations

import io
import sys
from pathlib import Path

import pytest

pymupdf = pytest.importorskip("pymupdf")
from fastapi.testclient import TestClient

PARSER_SERVICE_DIR = Path(__file__).resolve().parents[2] / "services" / "pdf-parser"


@pytest.fixture(scope="module")
def parser_client():
    # Save original app modules
    original_modules = {k: v for k, v in sys.modules.items() if k == "app" or k.startswith("app.")}
    for k in list(original_modules.keys()):
        del sys.modules[k]

    sys.path.insert(0, str(PARSER_SERVICE_DIR))
    try:
        from app.main import app as parser_app

        yield TestClient(parser_app)
    finally:
        if str(PARSER_SERVICE_DIR) in sys.path:
            sys.path.remove(str(PARSER_SERVICE_DIR))
        for k in list(sys.modules.keys()):
            if k == "app" or k.startswith("app."):
                del sys.modules[k]
        sys.modules.update(original_modules)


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


def test_health_check(parser_client):
    response = parser_client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["service"] == "pdf-parser"


def test_parse_invalid_file_extension(parser_client):
    response = parser_client.post(
        "/parse",
        files={"file": ("test.txt", b"plain text", "text/plain")},
    )
    assert response.status_code == 400
    assert "not a valid PDF document" in response.json()["detail"]


def test_parse_empty_pdf(parser_client):
    response = parser_client.post(
        "/parse",
        files={"file": ("empty.pdf", b"", "application/pdf")},
    )
    assert response.status_code == 400
    assert "empty" in response.json()["detail"].lower()


def test_parse_valid_pdf_lifecycle(parser_client):
    pdf_bytes = create_sample_pdf_bytes(
        title="Academic Research Paper", body="We present a novel neural architecture."
    )
    response = parser_client.post(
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
