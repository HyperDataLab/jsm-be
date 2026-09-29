"""Deterministic canonical XML serialization for :class:`ParsedDocument`."""

from __future__ import annotations

import os
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from defusedxml import ElementTree as DefusedET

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


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child(parent: ET.Element, name: str, text: str | None = None, **attrs: str) -> ET.Element:
    element = ET.SubElement(parent, name, attrs)
    if text is not None:
        element.text = text
    return element


def _optional_int(value: str | None) -> int | None:
    if value in (None, ""):
        return None
    return int(value)


class ParsedDocumentXmlSerializer:
    """Serializer with stable element/attribute ordering and safe XML parsing."""

    @staticmethod
    def serialize(document: ParsedDocument) -> bytes:
        root_attrs = {
            "schema-version": document.schema_version,
            "source-kind": document.source_kind.value,
        }
        if document.checksum:
            root_attrs["checksum"] = document.checksum
        root = ET.Element("parsed-document", root_attrs)

        metadata = ET.SubElement(root, "metadata")
        for key in ("title", "doi", "year", "journal", "abstract"):
            value = getattr(document.metadata, key)
            if value not in (None, ""):
                _child(metadata, key, str(value))
        authors = ET.SubElement(metadata, "authors")
        for author in document.metadata.authors:
            _child(authors, "author", author)

        pages = ET.SubElement(root, "pages")
        for page in sorted(document.pages, key=lambda item: item.page_number):
            page_element = _child(pages, "page", number=str(page.page_number))
            _child(page_element, "text", page.text)
            page_blocks = ET.SubElement(page_element, "blocks")
            for block in sorted(page.blocks, key=lambda item: item.order):
                ParsedDocumentXmlSerializer._serialize_block(page_blocks, block)

        _child(root, "full-text", document.full_text)

        blocks = ET.SubElement(root, "blocks")
        for block in sorted(document.blocks, key=lambda item: item.order):
            ParsedDocumentXmlSerializer._serialize_block(blocks, block)

        headings = ET.SubElement(root, "headings")
        for heading in sorted(document.headings, key=lambda item: item.order):
            attrs = {"level": str(heading.level), "order": str(heading.order)}
            if heading.page_number is not None:
                attrs["page"] = str(heading.page_number)
            _child(headings, "heading", heading.text, **attrs)

        sections = ET.SubElement(root, "sections")
        for section in sorted(document.sections, key=lambda item: item.order):
            attrs = {"order": str(section.order)}
            if section.level is not None:
                attrs["level"] = str(section.level)
            if section.page_start is not None:
                attrs["page-start"] = str(section.page_start)
            section_element = _child(sections, "section", title=section.title, **attrs)
            paragraphs = ET.SubElement(section_element, "paragraphs")
            for paragraph in section.paragraphs:
                _child(paragraphs, "paragraph", paragraph)

        tables = ET.SubElement(root, "tables")
        for table in sorted(document.tables, key=lambda item: item.order):
            attrs = {"order": str(table.order)}
            if table.page_number is not None:
                attrs["page"] = str(table.page_number)
            if table.caption:
                attrs["caption"] = table.caption
            table_element = ET.SubElement(tables, "table", attrs)
            rows = ET.SubElement(table_element, "rows")
            for row in table.rows:
                row_element = ET.SubElement(rows, "row")
                for cell in row:
                    _child(row_element, "cell", cell)

        references = ET.SubElement(root, "references")
        for reference in document.references:
            _child(references, "reference", reference)

        warnings = ET.SubElement(root, "warnings")
        for warning in document.warnings:
            _child(warnings, "warning", warning)

        return ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"

    @staticmethod
    def _serialize_block(parent: ET.Element, block: ParsedBlock) -> None:
        attrs = {"kind": block.kind, "order": str(block.order)}
        if block.page_number is not None:
            attrs["page"] = str(block.page_number)
        _child(parent, "block", block.text, **attrs)

    @staticmethod
    def deserialize(xml_content: bytes | str) -> ParsedDocument:
        try:
            root = DefusedET.fromstring(xml_content)
        except DefusedET.ParseError as exc:
            raise ValueError(f"Malformed parsed-document XML: {exc}") from exc
        if _local_name(root.tag) != "parsed-document":
            raise ValueError("Expected parsed-document XML root")

        source_kind = root.attrib.get("source-kind")
        if source_kind not in {kind.value for kind in ParsedSourceKind}:
            raise ValueError(f"Unsupported parsed-document source kind: {source_kind!r}")

        metadata_element = root.find("metadata")
        metadata = ParsedDocumentXmlSerializer._deserialize_metadata(metadata_element)
        pages = ParsedDocumentXmlSerializer._deserialize_pages(root.find("pages"))
        blocks = ParsedDocumentXmlSerializer._deserialize_blocks(root.find("blocks"))
        headings = ParsedDocumentXmlSerializer._deserialize_headings(root.find("headings"))
        sections = ParsedDocumentXmlSerializer._deserialize_sections(root.find("sections"))
        tables = ParsedDocumentXmlSerializer._deserialize_tables(root.find("tables"))
        references = [node.text or "" for node in root.findall("./references/reference")]
        warnings = [node.text or "" for node in root.findall("./warnings/warning")]
        full_text = root.findtext("full-text", default="")

        return ParsedDocument(
            schema_version=root.attrib.get("schema-version", "1"),
            source_kind=ParsedSourceKind(source_kind),
            checksum=root.attrib.get("checksum"),
            metadata=metadata,
            pages=pages,
            full_text=full_text,
            blocks=blocks,
            headings=headings,
            sections=sections,
            tables=tables,
            references=references,
            warnings=warnings,
        )

    @staticmethod
    def _deserialize_metadata(element: ET.Element | None) -> DocumentMetadata:
        if element is None:
            return DocumentMetadata()
        values = {
            key: element.findtext(key)
            for key in ("title", "doi", "journal", "abstract")
            if element.findtext(key) not in (None, "")
        }
        year = element.findtext("year")
        if year:
            values["year"] = int(year)
        values["authors"] = [node.text or "" for node in element.findall("./authors/author")]
        return DocumentMetadata.model_validate(values)

    @staticmethod
    def _deserialize_blocks(element: ET.Element | None) -> list[ParsedBlock]:
        if element is None:
            return []
        return [
            ParsedBlock(
                kind=node.attrib["kind"],
                text=node.text or "",
                order=int(node.attrib.get("order", index)),
                page_number=_optional_int(node.attrib.get("page")),
            )
            for index, node in enumerate(element.findall("block"))
        ]

    @staticmethod
    def _deserialize_pages(element: ET.Element | None) -> list[ParsedPage]:
        if element is None:
            return []
        pages: list[ParsedPage] = []
        for node in element.findall("page"):
            page_number = int(node.attrib["number"])
            blocks_element = node.find("blocks")
            blocks = ParsedDocumentXmlSerializer._deserialize_blocks(blocks_element)
            pages.append(
                ParsedPage(
                    page_number=page_number,
                    text=node.findtext("text", default=""),
                    blocks=blocks,
                )
            )
        return pages

    @staticmethod
    def _deserialize_headings(element: ET.Element | None) -> list[ParsedHeading]:
        if element is None:
            return []
        return [
            ParsedHeading(
                text=node.text or "",
                level=int(node.attrib["level"]),
                order=int(node.attrib.get("order", index)),
                page_number=_optional_int(node.attrib.get("page")),
            )
            for index, node in enumerate(element.findall("heading"))
        ]

    @staticmethod
    def _deserialize_sections(element: ET.Element | None) -> list[ParsedSection]:
        if element is None:
            return []
        sections: list[ParsedSection] = []
        for index, node in enumerate(element.findall("section")):
            sections.append(
                ParsedSection(
                    title=node.attrib.get("title", ""),
                    paragraphs=[
                        paragraph.text or "" for paragraph in node.findall("./paragraphs/paragraph")
                    ],
                    level=_optional_int(node.attrib.get("level")),
                    order=int(node.attrib.get("order", index)),
                    page_start=_optional_int(node.attrib.get("page-start")),
                )
            )
        return sections

    @staticmethod
    def _deserialize_tables(element: ET.Element | None) -> list[ParsedTable]:
        if element is None:
            return []
        tables: list[ParsedTable] = []
        for index, node in enumerate(element.findall("table")):
            rows = [
                [cell.text or "" for cell in row.findall("cell")]
                for row in node.findall("./rows/row")
            ]
            tables.append(
                ParsedTable(
                    rows=rows,
                    caption=node.attrib.get("caption"),
                    order=int(node.attrib.get("order", index)),
                    page_number=_optional_int(node.attrib.get("page")),
                )
            )
        return tables

    @classmethod
    def write_atomic(cls, document: ParsedDocument, destination: str | Path) -> Path:
        """Write a complete canonical document and atomically publish it."""

        path = Path(destination)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = cls.serialize(document)
        temp_name: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb", dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False
            ) as temp_file:
                temp_name = temp_file.name
                temp_file.write(payload)
                temp_file.flush()
                os.fsync(temp_file.fileno())
            os.replace(temp_name, path)
        finally:
            if temp_name and os.path.exists(temp_name):
                os.unlink(temp_name)
        return path

    # Friendly aliases for callers that use stream terminology.
    dumps = serialize
    loads = deserialize


CanonicalXmlSerializer = ParsedDocumentXmlSerializer


def serialize_parsed_document(document: ParsedDocument) -> bytes:
    return ParsedDocumentXmlSerializer.serialize(document)


def deserialize_parsed_document(xml_content: bytes | str) -> ParsedDocument:
    return ParsedDocumentXmlSerializer.deserialize(xml_content)


def serialize(document: ParsedDocument) -> bytes:
    return ParsedDocumentXmlSerializer.serialize(document)


def deserialize(xml_content: bytes | str) -> ParsedDocument:
    return ParsedDocumentXmlSerializer.deserialize(xml_content)
