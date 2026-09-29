"""Typed, library-independent representation of a parsed scholarly document.

The pipeline stores this model's derived projection in ``JobArticle.parsed_data``.
It deliberately contains text and structured values only: parser-library objects,
Markdown ASTs, page images, and source PDF bytes never cross this boundary.
"""

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ParsedSourceKind(StrEnum):
    PDF = "pdf"
    XML = "xml"


class DocumentMetadata(BaseModel):
    """Metadata that can be supplied by the fetcher or discovered by a parser."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = None
    doi: str | None = None
    year: int | None = None
    authors: list[str] = Field(default_factory=list)
    journal: str | None = None
    abstract: str | None = None


class ParsedBlock(BaseModel):
    """A text/table block in reading order."""

    model_config = ConfigDict(extra="forbid")

    kind: str = Field(description="heading, paragraph, or table")
    text: str
    order: int = Field(ge=0)
    page_number: int | None = Field(default=None, ge=1)


class ParsedHeading(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str
    level: int = Field(ge=1, le=6)
    order: int = Field(ge=0)
    page_number: int | None = Field(default=None, ge=1)


class ParsedTable(BaseModel):
    """A table represented as cells, never as Markdown or a library object."""

    model_config = ConfigDict(extra="forbid")

    rows: list[list[str]] = Field(default_factory=list)
    caption: str | None = None
    order: int = Field(ge=0)
    page_number: int | None = Field(default=None, ge=1)

    @property
    def text(self) -> str:
        return "\n".join(" | ".join(row) for row in self.rows)


class ParsedPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page_number: int = Field(ge=1)
    text: str = ""
    blocks: list[ParsedBlock] = Field(default_factory=list)


class ParsedSection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str
    paragraphs: list[str] = Field(default_factory=list)
    level: int | None = Field(default=None, ge=1, le=6)
    order: int = Field(default=0, ge=0)
    page_start: int | None = Field(default=None, ge=1)


class ParsedDocument(BaseModel):
    """Canonical internal parser result shared by all parser implementations."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: str = "1"
    source_kind: ParsedSourceKind
    checksum: str | None = None
    metadata: DocumentMetadata = Field(default_factory=DocumentMetadata)
    pages: list[ParsedPage] = Field(default_factory=list)
    full_text: str = ""
    blocks: list[ParsedBlock] = Field(default_factory=list)
    headings: list[ParsedHeading] = Field(default_factory=list)
    sections: list[ParsedSection] = Field(default_factory=list)
    tables: list[ParsedTable] = Field(default_factory=list)
    references: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    def to_normalized_data(self, *, canonical_xml_path: str | None = None) -> dict[str, Any]:
        """Return the legacy projection while retaining useful parser metadata."""

        data: dict[str, Any] = {
            "schema_version": self.schema_version,
            "source_kind": self.source_kind.value,
            "checksum": self.checksum,
            "metadata": self.metadata.model_dump(mode="json"),
            "full_text": self.full_text,
            "blocks": [block.model_dump(mode="json") for block in self.blocks],
            "headings": [heading.model_dump(mode="json") for heading in self.headings],
            "tables": [table.model_dump(mode="json") for table in self.tables],
            "references": list(self.references),
            "warnings": list(self.warnings),
            # Keep this exact title/paragraphs shape for NormalizerStage and existing consumers.
            "sections": [
                {"title": section.title, "paragraphs": list(section.paragraphs)}
                for section in self.sections
            ],
        }
        if canonical_xml_path:
            data["canonical_xml_path"] = canonical_xml_path
        return data
