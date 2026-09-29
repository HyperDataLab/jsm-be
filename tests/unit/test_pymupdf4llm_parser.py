from app.pipeline.parsers.parsed_document import DocumentMetadata, ParsedSourceKind
from app.pipeline.parsers.pymupdf4llm_parser import PyMuPDF4LLMParser


def test_pymupdf4llm_adapter_maps_page_chunks_and_drops_image_artifacts():
    calls = []

    def converter(document, **kwargs):
        calls.append((document, kwargs))
        return [
            {
                "metadata": {"page": 2},
                "text": (
                    "# Introduction\n\n"
                    "Visible paragraph.\n\n"
                    "![figure](figure.png)\n\n"
                    "| Metric | Value |\n| --- | --- |\n| F1 | 0.95 |"
                ),
            }
        ]

    parsed = PyMuPDF4LLMParser(
        markdown_converter=converter,
        document_opener=lambda raw: None,
    ).parse(
        b"%PDF-fake",
        metadata=DocumentMetadata(title="Supplied title"),
    )

    assert parsed.source_kind is ParsedSourceKind.PDF
    assert parsed.metadata.title == "Supplied title"
    assert parsed.pages[0].page_number == 2
    assert parsed.sections[0].paragraphs == ["Visible paragraph."]
    assert parsed.tables[0].rows == [["Metric", "Value"], ["F1", "0.95"]]
    assert "figure.png" not in parsed.full_text
    assert all(isinstance(block.text, str) for block in parsed.blocks)
    assert calls[0][1]["write_images"] is False
    assert calls[0][1]["embed_images"] is False


def test_pymupdf4llm_parser_reports_optional_capability_failure(monkeypatch):
    parser = PyMuPDF4LLMParser()

    def missing_import(name):
        raise ImportError(name)

    monkeypatch.setattr(
        "app.pipeline.parsers.pymupdf4llm_parser.importlib.import_module", missing_import
    )

    try:
        parser.parse(b"%PDF-fake")
    except Exception as exc:
        assert getattr(exc, "code", None) == "capability_unavailable"
        assert getattr(exc, "capability", None) == "pdf"
    else:
        raise AssertionError("Expected an actionable optional-dependency error")
