"""Parser boundary and the XML compatibility implementation.

Only values from :mod:`parsed_document` leave this module.  In particular,
callers never need to know whether a document came from XML, Markdown, fitz, or
PyMuPDF4LLM.
"""

from __future__ import annotations

import hashlib
import re
import xml.etree.ElementTree as ET
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal, Protocol, runtime_checkable

from defusedxml import ElementTree as DefusedET
from pydantic import BaseModel, ConfigDict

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

DocumentSource = bytes | bytearray | str | Path


class ParserCapabilities(BaseModel):
    model_config = ConfigDict(frozen=True)

    source_kinds: tuple[Literal["pdf", "xml"], ...]
    supports_tables: bool = True
    supports_metadata: bool = True
    excludes_images: bool = True


class DocumentParserError(RuntimeError):
    """Actionable parser failure that can be persisted on a failed article."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "parser_error",
        capability: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.capability = capability


ParserError = DocumentParserError


@runtime_checkable
class DocumentParser(Protocol):
    """Common parser contract consumed by ``ParserStage``."""

    @property
    def capabilities(self) -> ParserCapabilities: ...

    def parse(
        self,
        source: DocumentSource,
        *,
        metadata: DocumentMetadata | Mapping[str, Any] | None = None,
        checksum: str | None = None,
    ) -> ParsedDocument: ...


_SKIPPED_XML_TAGS = {
    "back",
    "caption",
    "disp-formula",
    "fig",
    "figure",
    "formula",
    "graphic",
    "inline-formula",
    "inline-graphic",
    "media",
    "ref-list",
}
_REFERENCE_DIV_TYPES = {"references", "bibliography", "reference"}
_SECTION_NAMES = {"sec", "div"}


def _source_bytes(source: DocumentSource) -> bytes:
    if isinstance(source, bytes):
        return source
    if isinstance(source, bytearray):
        return bytes(source)
    if isinstance(source, (str, Path)):
        try:
            return Path(source).read_bytes()
        except OSError as exc:
            raise DocumentParserError(
                f"Unable to read parser source: {exc}", code="source_read_error"
            ) from exc
    raise DocumentParserError("Unsupported parser source type", code="invalid_source")


def _clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _tag_name(element: ET.Element) -> str:
    return element.tag.rsplit("}", 1)[-1].lower() if isinstance(element.tag, str) else ""


def _element_text(element: ET.Element, *, skip: set[str] | None = None) -> str:
    skip = skip or set()

    def collect(node: ET.Element) -> list[str]:
        if _tag_name(node) in skip:
            return []
        values: list[str] = []
        if node.text:
            values.append(node.text)
        for child in list(node):
            values.extend(collect(child))
            if child.tail:
                values.append(child.tail)
        return values

    return _clean_text(" ".join(collect(element)))


def _descendants(element: ET.Element, names: set[str]) -> list[ET.Element]:
    return [node for node in element.iter() if _tag_name(node) in names]


def _first_descendant(element: ET.Element, names: set[str]) -> ET.Element | None:
    return next((node for node in element.iter() if _tag_name(node) in names), None)


def _metadata_from_input(metadata: DocumentMetadata | Mapping[str, Any] | None) -> DocumentMetadata:
    if metadata is None:
        return DocumentMetadata()
    if isinstance(metadata, DocumentMetadata):
        return metadata
    return DocumentMetadata.model_validate(dict(metadata))


def _merge_metadata(discovered: DocumentMetadata, supplied: DocumentMetadata) -> DocumentMetadata:
    values = discovered.model_dump()
    supplied_values = supplied.model_dump()
    for key, value in supplied_values.items():
        if value not in (None, [], ""):
            values[key] = value
    return DocumentMetadata.model_validate(values)


def _warnings_for(metadata: DocumentMetadata, sections: list[ParsedSection]) -> list[str]:
    warnings: list[str] = []
    if not metadata.title:
        warnings.append("missing_title")
    if not metadata.abstract and not any(
        section.title.lower() == "abstract" for section in sections
    ):
        warnings.append("missing_abstract")
    return warnings


class XmlDocumentParser:
    """Parse publisher JATS/TEI XML into the shared normalized model."""

    @property
    def capabilities(self) -> ParserCapabilities:
        return ParserCapabilities(source_kinds=("xml",), supports_tables=True)

    def parse(
        self,
        source: DocumentSource,
        *,
        metadata: DocumentMetadata | Mapping[str, Any] | None = None,
        checksum: str | None = None,
    ) -> ParsedDocument:
        raw = _source_bytes(source)
        if not raw.strip():
            raise DocumentParserError("XML source is empty", code="empty_source", capability="xml")
        try:
            root = DefusedET.fromstring(raw)
        except DefusedET.ParseError as exc:
            raise DocumentParserError(
                f"Malformed XML source: {exc}", code="malformed_xml", capability="xml"
            ) from exc

        supplied = _metadata_from_input(metadata)
        discovered = self._discover_metadata(root)
        final_metadata = _merge_metadata(discovered, supplied)
        sections = self._sections(root)
        tables = self._tables(root)
        references = self._references(root)

        blocks: list[ParsedBlock] = []
        headings: list[ParsedHeading] = []
        order = 0
        for section in sections:
            if section.title:
                headings.append(
                    ParsedHeading(
                        text=section.title,
                        level=section.level or 1,
                        order=order,
                        page_number=section.page_start,
                    )
                )
                blocks.append(
                    ParsedBlock(
                        kind="heading",
                        text=section.title,
                        order=order,
                        page_number=section.page_start,
                    )
                )
                order += 1
            for paragraph in section.paragraphs:
                blocks.append(ParsedBlock(kind="paragraph", text=paragraph, order=order))
                order += 1
        for table in tables:
            blocks.append(
                ParsedBlock(
                    kind="table",
                    text=table.text,
                    order=order,
                    page_number=table.page_number,
                )
            )
            order += 1

        full_text = "\n\n".join(
            paragraph for section in sections for paragraph in section.paragraphs if paragraph
        )
        page = ParsedPage(page_number=1, text=full_text, blocks=blocks) if full_text else None
        return ParsedDocument(
            source_kind=ParsedSourceKind.XML,
            checksum=checksum or hashlib.sha256(raw).hexdigest(),
            metadata=final_metadata,
            pages=[page] if page else [],
            full_text=full_text,
            blocks=blocks,
            headings=headings,
            sections=sections,
            tables=tables,
            references=references,
            warnings=_warnings_for(final_metadata, sections),
        )

    def _discover_metadata(self, root: ET.Element) -> DocumentMetadata:
        title_node = _first_descendant(root, {"article-title", "title"})
        title = (
            _element_text(title_node, skip=_SKIPPED_XML_TAGS) if title_node is not None else None
        )

        authors: list[str] = []
        for author in _descendants(root, {"contrib"}):
            name_node = _first_descendant(author, {"name"})
            if name_node is None:
                name_node = author
            name = _element_text(name_node, skip=_SKIPPED_XML_TAGS)
            if name:
                authors.append(name)
        if not authors:
            for name_node in _descendants(root, {"name"}):
                name = _element_text(name_node, skip=_SKIPPED_XML_TAGS)
                if name and name not in authors:
                    authors.append(name)

        doi = None
        for node in _descendants(root, {"article-id", "idno"}):
            identifier_type = (
                node.attrib.get("pub-id-type") or node.attrib.get("type") or ""
            ).lower()
            value = _element_text(node)
            if value and (identifier_type == "doi" or value.lower().startswith("10.")):
                doi = value
                break

        year = None
        for node in _descendants(root, {"pub-date", "date", "year"}):
            year_node = node if _tag_name(node) == "year" else _first_descendant(node, {"year"})
            value = _element_text(year_node) if year_node is not None else _element_text(node)
            match = re.search(r"\b(18|19|20|21)\d{2}\b", value)
            if match:
                year = int(match.group(0))
                break

        abstract_node = _first_descendant(root, {"abstract"})
        abstract = (
            _element_text(abstract_node, skip=_SKIPPED_XML_TAGS)
            if abstract_node is not None
            else None
        )
        return DocumentMetadata(
            title=title or None,
            doi=doi,
            year=year,
            authors=authors,
            abstract=abstract or None,
        )

    def _section_nodes(self, root: ET.Element) -> list[ET.Element]:
        body_node = _first_descendant(root, {"body"})
        body = body_node if body_node is not None else root
        result: list[ET.Element] = []

        def visit(parent: ET.Element) -> None:
            for child in list(parent):
                name = _tag_name(child)
                section_type = (child.attrib.get("type") or "").lower()
                if name in _SECTION_NAMES and section_type not in _REFERENCE_DIV_TYPES:
                    result.append(child)
                elif name not in _SKIPPED_XML_TAGS:
                    visit(child)

        visit(body)
        return result

    def _sections(self, root: ET.Element) -> list[ParsedSection]:
        sections: list[ParsedSection] = []
        abstract_node = _first_descendant(root, {"abstract"})
        if abstract_node is not None:
            paragraphs = self._paragraphs(abstract_node)
            if paragraphs:
                sections.append(ParsedSection(title="Abstract", paragraphs=paragraphs, order=0))

        for node in self._section_nodes(root):
            title_node = next(
                (child for child in list(node) if _tag_name(child) in {"title", "head"}), None
            )
            title = (
                _element_text(title_node, skip=_SKIPPED_XML_TAGS)
                if title_node is not None
                else "Untitled Section"
            )
            paragraphs = self._paragraphs(node)
            if paragraphs:
                sections.append(
                    ParsedSection(
                        title=title or "Untitled Section",
                        paragraphs=paragraphs,
                        level=int(node.attrib.get("level", "1"))
                        if node.attrib.get("level", "1").isdigit()
                        else 1,
                        order=len(sections),
                    )
                )

        if not sections:
            body_node = _first_descendant(root, {"body", "text"})
            body = body_node if body_node is not None else root
            paragraphs = self._paragraphs(body)
            if paragraphs:
                sections.append(ParsedSection(title="Main Content", paragraphs=paragraphs, order=0))
        return sections

    def _paragraphs(self, parent: ET.Element) -> list[str]:
        paragraphs: list[str] = []

        def visit(node: ET.Element) -> None:
            for child in list(node):
                name = _tag_name(child)
                if name in _SECTION_NAMES:
                    continue
                if name == "p":
                    text = _element_text(child, skip=_SKIPPED_XML_TAGS)
                    if text:
                        paragraphs.append(text)
                elif name not in _SKIPPED_XML_TAGS:
                    visit(child)

        visit(parent)
        return paragraphs

    def _tables(self, root: ET.Element) -> list[ParsedTable]:
        tables: list[ParsedTable] = []
        wrappers = _descendants(root, {"table-wrap"})
        if not wrappers:
            wrappers = _descendants(root, {"table"})
        for index, wrapper in enumerate(wrappers):
            rows: list[list[str]] = []
            for row in _descendants(wrapper, {"tr"}):
                cells = [
                    _element_text(cell, skip=_SKIPPED_XML_TAGS)
                    for cell in list(row)
                    if _tag_name(cell) in {"th", "td", "entry"}
                ]
                if cells:
                    rows.append(cells)
            if not rows:
                text = _element_text(wrapper, skip=_SKIPPED_XML_TAGS)
                if text:
                    rows = [[text]]
            if rows:
                caption_node = _first_descendant(wrapper, {"caption", "label"})
                tables.append(
                    ParsedTable(
                        rows=rows,
                        caption=_element_text(caption_node) if caption_node is not None else None,
                        order=index,
                        page_number=1,
                    )
                )
        return tables

    def _references(self, root: ET.Element) -> list[str]:
        references: list[str] = []
        for ref_list in _descendants(root, {"ref-list"}):
            for ref in _descendants(ref_list, {"ref", "biblStruct"}):
                text = _element_text(ref, skip={"graphic", "inline-graphic", "media"})
                if text:
                    references.append(text)
        return references
