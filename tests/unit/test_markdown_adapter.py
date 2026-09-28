from __future__ import annotations

from unittest.mock import MagicMock, patch

from app.pipeline.markdown_adapter import MarkdownSectionParser
from app.pipeline.pdf_parser_client import PdfParserClient


def test_markdown_section_parser_standard_academic():
    md = """
# Introduction
This is the first paragraph of the introduction detailing the context of our research.

Here is the second paragraph providing background information on deep learning.

## 2. Methodology
In this study, we employed a transformer-based neural network architecture.

Training was conducted across five distinct epochs with AdamW optimization.

### 2.1 Dataset Description
The dataset contains over 50,000 peer-reviewed academic papers.

## 3. References
1. Vaswani et al., Attention is all you need, NeurIPS 2017.
2. Devlin et al., BERT pre-training of deep bidirectional transformers, NAACL 2019.
"""
    sections = MarkdownSectionParser.parse_markdown_sections(md)
    titles = [s["title"] for s in sections]

    assert "Introduction" in titles
    assert "2. Methodology" in titles
    assert "2.1 Dataset Description" in titles
    assert "3. References" not in titles
    assert all("References" not in s["title"] for s in sections)

    # Check paragraph counts
    intro_sec = next(s for s in sections if s["title"] == "Introduction")
    assert len(intro_sec["paragraphs"]) == 2
    assert "context of our research" in intro_sec["paragraphs"][0]


def test_markdown_section_parser_no_headings_fallback():
    md = """
This is an introductory block of text without explicit headings in the PDF file.

Another substantive paragraph describing the experimental setup and quantitative results.
"""
    sections = MarkdownSectionParser.parse_markdown_sections(md)
    assert len(sections) == 1
    assert sections[0]["title"] == "Main Content"
    assert len(sections[0]["paragraphs"]) == 2


def test_markdown_section_parser_cleans_markdown_formatting():
    md = """
# Results and Analysis
We observed a **significant improvement** when applying the [proposed method](https://example.com/method).

The accuracy increased from *78.5%* to `94.2%` across all benchmark evaluations.
"""
    sections = MarkdownSectionParser.parse_markdown_sections(md)
    assert len(sections) == 1
    p1 = sections[0]["paragraphs"][0]
    p2 = sections[0]["paragraphs"][1]

    # Markdown syntax stripped
    assert "**" not in p1
    assert "significant improvement" in p1
    assert "[proposed method]" not in p1
    assert "proposed method" in p1
    assert "`94.2%`" not in p2
    assert "94.2%" in p2


def test_pdf_parser_client_is_alive_and_sync():
    client = PdfParserClient(base_url="http://mock-parser:8000")

    with patch("httpx.Client.get") as mock_get:
        mock_get.return_value = MagicMock(status_code=200, json=lambda: {"status": "ok"})
        assert client.is_alive() is True

    with patch("httpx.Client.get") as mock_get:
        mock_get.side_effect = Exception("Connection refused")
        assert client.is_alive() is False

    with patch("httpx.Client.post") as mock_post:
        mock_post.return_value = MagicMock(
            status_code=200,
            json=lambda: {
                "filename": "test.pdf",
                "markdown": "# Header\n\nContent paragraph.",
                "pages": [{"page": 1, "text": "Content"}],
                "metadata": {"page_count": 1},
            },
        )
        res = client.parse_pdf_sync(b"%PDF-1.4 mock")
        assert res["filename"] == "test.pdf"
        assert "# Header" in res["markdown"]

        md_text = client.parse_pdf_to_markdown_sync(b"%PDF-1.4 mock")
        assert md_text == "# Header\n\nContent paragraph."
