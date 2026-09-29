"""Parser contracts and implementations used by the document pipeline."""

from app.pipeline.parsers.document_parser import (
    DocumentParser,
    DocumentParserError,
    ParserCapabilities,
    ParserError,
    XmlDocumentParser,
)
from app.pipeline.parsers.parsed_document import (
    DocumentMetadata,
    ParsedBlock,
    ParsedDocument,
    ParsedHeading,
    ParsedPage,
    ParsedSection,
    ParsedSourceKind,
    ParsedTable,
)
from app.pipeline.parsers.pymupdf4llm_parser import PyMuPDF4LLMParser
from app.pipeline.parsers.xml_serializer import CanonicalXmlSerializer, ParsedDocumentXmlSerializer

__all__ = [
    "DocumentMetadata",
    "DocumentParser",
    "DocumentParserError",
    "ParserError",
    "CanonicalXmlSerializer",
    "ParsedBlock",
    "ParsedDocument",
    "ParsedDocumentXmlSerializer",
    "ParsedHeading",
    "ParsedPage",
    "ParsedSection",
    "ParsedSourceKind",
    "ParsedTable",
    "ParserCapabilities",
    "PyMuPDF4LLMParser",
    "XmlDocumentParser",
]
