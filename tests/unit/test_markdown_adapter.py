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


def test_pdf_parser_client_uses_pypdf_in_local_mode():
    client = PdfParserClient()
    page = MagicMock()
    page.extract_text.return_value = (
        "This is a complete research paragraph with enough selectable text "
        "to verify that the local PDF parser can prepare content for normalization."
    )
    reader = MagicMock(pages=[page])

    with (
        patch("app.pipeline.pdf_parser_client.settings.LOCAL_MODE", True),
        patch("app.pipeline.pdf_parser_client.PdfReader", return_value=reader) as pdf_reader,
        patch("httpx.Client.post") as mock_post,
    ):
        result = client.parse_pdf_sync(b"%PDF-1.4 mock", filename="article.pdf")

    assert result["filename"] == "article.pdf"
    assert "complete research paragraph" in result["markdown"]
    assert result["metadata"] == {"page_count": 1, "parser": "pypdf"}
    pdf_reader.assert_called_once()
    mock_post.assert_not_called()


def test_markdown_to_tei_xml_conversion():
    from bs4 import BeautifulSoup

    from app.pipeline.markdown_adapter import MarkdownToTeiXml

    sample_md = """
# Abstract
This paper introduces an innovative neural architecture.

# 1. Introduction & Background
Recent developments in transformer architectures have reshaped scientific NLP tasks.

## 2. Methodology & Materials
We deployed a multi-stage tokenizer with AdamW optimization across 10 epochs.

## 3. Results
The benchmark achieved 95.8% precision on academic texts.

## 4. Conclusion
In conclusion, the proposed pipeline is robust and scalable.
"""

    tei_bytes = MarkdownToTeiXml.convert_markdown_to_tei_xml(
        markdown_text=sample_md,
        title="Novel Neural Architecture for Scientific Text",
        doi="https://doi.org/10.1234/test.001",
        year=2024,
    )

    assert isinstance(tei_bytes, bytes)
    assert b"<?xml" in tei_bytes
    assert b"<TEI" in tei_bytes

    # Parse with BeautifulSoup to verify well-formed XML
    soup = BeautifulSoup(tei_bytes, "lxml-xml")
    assert soup.find("title").get_text() == "Novel Neural Architecture for Scientific Text"
    assert soup.find("idno").get_text() == "https://doi.org/10.1234/test.001"

    divs = soup.find_all("div")
    assert len(divs) >= 4
    types = [d.get("type") for d in divs]
    assert "abstract" in types
    assert "intro" in types
    assert "methods" in types
    assert "results" in types
    assert "conclusion" in types
