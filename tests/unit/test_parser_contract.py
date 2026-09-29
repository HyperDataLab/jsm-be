from app.pipeline.parsers.document_parser import XmlDocumentParser
from app.pipeline.parsers.parsed_document import (
    DocumentMetadata,
    ParsedBlock,
    ParsedDocument,
    ParsedSection,
    ParsedSourceKind,
)
from app.pipeline.parsers.xml_serializer import ParsedDocumentXmlSerializer


def test_canonical_xml_is_deterministic_and_round_trips_without_images():
    document = ParsedDocument(
        source_kind=ParsedSourceKind.XML,
        checksum="abc123",
        metadata=DocumentMetadata(title="Example", doi="10.1234/example", year=2026),
        full_text="A paragraph.",
        blocks=[ParsedBlock(kind="paragraph", text="A paragraph.", order=0)],
        sections=[ParsedSection(title="Introduction", paragraphs=["A paragraph."], order=0)],
    )

    first = ParsedDocumentXmlSerializer.serialize(document)
    second = ParsedDocumentXmlSerializer.serialize(document)

    assert first == second
    assert b"<image" not in first
    assert b"%PDF" not in first
    assert ParsedDocumentXmlSerializer.deserialize(first) == document


def test_xml_parser_preserves_legacy_section_projection_and_excludes_graphics():
    source = b"""
    <article>
      <front><article-meta>
        <article-title>XML Article</article-title>
        <abstract><p>Short abstract.</p></abstract>
      </article-meta></front>
      <body>
        <sec><title>Introduction</title><p>Body paragraph with enough content.</p>
          <fig><caption>Ignore this image</caption><graphic href="figure.png"/></fig>
        </sec>
      </body>
    </article>
    """

    parsed = XmlDocumentParser().parse(source)
    projection = parsed.to_normalized_data()

    assert parsed.metadata.title == "XML Article"
    assert [section["title"] for section in projection["sections"]] == [
        "Abstract",
        "Introduction",
    ]
    assert "Ignore this image" not in parsed.full_text
    assert projection["sections"][1]["paragraphs"] == ["Body paragraph with enough content."]
