"""PyMuPDF4LLM adapter that emits only the shared parsed-document model."""

# The paragraph flusher intentionally closes over current page/chunk state.
# ruff: noqa: B023

from __future__ import annotations

import hashlib
import importlib
import re
from collections.abc import Callable, Mapping
from typing import Any

from app.pipeline.parsers.document_parser import (
    DocumentParserError,
    DocumentSource,
    ParserCapabilities,
    _clean_text,
    _merge_metadata,
    _metadata_from_input,
    _source_bytes,
    _warnings_for,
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


class PyMuPDF4LLMParser:
    """Parse PDF bytes with an optional, lazily imported PyMuPDF4LLM module.

    ``markdown_converter`` and ``document_opener`` are intentionally injectable
    so contract tests can run without installing the optional PDF dependency.
    The injected converter may return either the normal Markdown string or
    PyMuPDF4LLM's page-chunk dictionaries.
    """

    def __init__(
        self,
        markdown_converter: Callable[..., Any] | None = None,
        document_opener: Callable[..., Any] | None = None,
    ) -> None:
        self._markdown_converter = markdown_converter
        self._document_opener = document_opener

    @property
    def capabilities(self) -> ParserCapabilities:
        return ParserCapabilities(source_kinds=("pdf",), supports_tables=True)

    def parse(
        self,
        source: DocumentSource,
        *,
        metadata: DocumentMetadata | Mapping[str, Any] | None = None,
        checksum: str | None = None,
    ) -> ParsedDocument:
        raw = _source_bytes(source)
        if not raw:
            raise DocumentParserError("PDF source is empty", code="empty_source", capability="pdf")

        converter = self._load_converter()
        document = None
        converter_input: Any = raw
        try:
            document = self._open_pdf(raw)
            if document is not None:
                converter_input = document
            converted = self._call_converter(converter, converter_input)
        except DocumentParserError:
            raise
        except Exception as exc:
            raise DocumentParserError(
                f"PyMuPDF4LLM failed to parse PDF: {exc}",
                code="pdf_parse_error",
                capability="pdf",
            ) from exc
        finally:
            close = getattr(document, "close", None)
            if callable(close):
                close()

        chunks = self._page_chunks(converted)
        return self._build_document(
            chunks,
            supplied_metadata=_metadata_from_input(metadata),
            checksum=checksum or hashlib.sha256(raw).hexdigest(),
        )

    def _load_converter(self) -> Callable[..., Any]:
        if self._markdown_converter is not None:
            return self._markdown_converter
        try:
            module = importlib.import_module("pymupdf4llm")
        except ImportError as exc:
            raise DocumentParserError(
                "PyMuPDF4LLM is not installed; PDF parsing capability is unavailable",
                code="capability_unavailable",
                capability="pdf",
            ) from exc
        converter = getattr(module, "to_markdown", None)
        if not callable(converter):
            raise DocumentParserError(
                "Installed PyMuPDF4LLM does not expose to_markdown",
                code="capability_unavailable",
                capability="pdf",
            )
        return converter

    def _open_pdf(self, raw: bytes) -> Any | None:
        if self._document_opener is not None:
            return self._document_opener(raw)
        try:
            fitz = importlib.import_module("fitz")
        except ImportError:
            # A test double or a future PyMuPDF4LLM version may accept bytes.
            return None
        try:
            return fitz.open(stream=raw, filetype="pdf")
        except Exception as exc:
            raise DocumentParserError(
                f"Unable to open PDF source: {exc}", code="invalid_pdf", capability="pdf"
            ) from exc

    @staticmethod
    def _call_converter(converter: Callable[..., Any], document: Any) -> Any:
        # These options prevent image files and image payloads from being produced.
        try:
            return converter(
                document,
                page_chunks=True,
                write_images=False,
                embed_images=False,
            )
        except TypeError:
            try:
                return converter(document, page_chunks=True)
            except TypeError:
                return converter(document)

    @staticmethod
    def _page_chunks(converted: Any) -> list[tuple[int, str, Mapping[str, Any] | None]]:
        if isinstance(converted, str):
            return [(1, converted, None)]
        if isinstance(converted, Mapping):
            converted = [converted]
        if not isinstance(converted, (list, tuple)):
            return [(1, str(converted), None)]

        chunks: list[tuple[int, str, Mapping[str, Any] | None]] = []
        for index, chunk in enumerate(converted, start=1):
            if isinstance(chunk, str):
                chunks.append((index, chunk, None))
                continue
            if isinstance(chunk, Mapping):
                chunk_metadata = chunk.get("metadata")
                if not isinstance(chunk_metadata, Mapping):
                    chunk_metadata = None
                page_value = chunk.get("page_number") or chunk.get("page")
                if page_value is None and chunk_metadata:
                    page_value = chunk_metadata.get("page_number") or chunk_metadata.get("page")
                try:
                    page_number = max(1, int(page_value or index))
                except (TypeError, ValueError):
                    page_number = index
                text = chunk.get("text") or chunk.get("markdown") or ""
                chunks.append((page_number, text if isinstance(text, str) else str(text), chunk))
                continue
            chunks.append((index, str(chunk), None))
        return chunks or [(1, "", None)]

    def _build_document(
        self,
        chunks: list[tuple[int, str, Mapping[str, Any] | None]],
        *,
        supplied_metadata: DocumentMetadata,
        checksum: str,
    ) -> ParsedDocument:
        section_values: list[dict[str, Any]] = []
        references: list[str] = []
        headings: list[ParsedHeading] = []
        tables: list[ParsedTable] = []
        blocks: list[ParsedBlock] = []
        pages: list[ParsedPage] = []
        current_section: dict[str, Any] | None = None
        in_references = False
        block_order = 0
        heading_order = 0
        table_order = 0

        for page_number, raw_text, raw_chunk in chunks:
            text = self._remove_images(raw_text)
            page_blocks: list[ParsedBlock] = []
            lines = text.splitlines()
            paragraph_lines: list[str] = []

            def flush_paragraph() -> None:
                nonlocal block_order, current_section
                paragraph = _clean_text(" ".join(paragraph_lines))
                paragraph_lines.clear()
                if not paragraph:
                    return
                block = ParsedBlock(
                    kind="paragraph", text=paragraph, order=block_order, page_number=page_number
                )
                block_order += 1
                blocks.append(block)
                page_blocks.append(block)
                if in_references:
                    references.append(paragraph)
                    return
                if current_section is None:
                    current_section = {
                        "title": "Main Content",
                        "paragraphs": [],
                        "level": None,
                        "order": len(section_values),
                        "page_start": page_number,
                    }
                    section_values.append(current_section)
                current_section["paragraphs"].append(paragraph)

            index = 0
            while index < len(lines):
                line = lines[index].strip()
                heading_match = re.match(r"^(#{1,6})\s+(.+?)\s*#*\s*$", line)
                if heading_match:
                    flush_paragraph()
                    level = len(heading_match.group(1))
                    heading_text = _clean_text(heading_match.group(2))
                    heading = ParsedHeading(
                        text=heading_text,
                        level=level,
                        order=heading_order,
                        page_number=page_number,
                    )
                    heading_order += 1
                    headings.append(heading)
                    block = ParsedBlock(
                        kind="heading",
                        text=heading_text,
                        order=block_order,
                        page_number=page_number,
                    )
                    block_order += 1
                    blocks.append(block)
                    page_blocks.append(block)
                    in_references = heading_text.lower() in {
                        "references",
                        "bibliography",
                        "works cited",
                    }
                    if in_references:
                        current_section = None
                    else:
                        current_section = {
                            "title": heading_text,
                            "paragraphs": [],
                            "level": level,
                            "order": len(section_values),
                            "page_start": page_number,
                        }
                        section_values.append(current_section)
                    index += 1
                    continue

                if self._is_table_start(lines, index):
                    flush_paragraph()
                    table_lines = [lines[index], lines[index + 1]]
                    index += 2
                    while index < len(lines) and "|" in lines[index] and lines[index].strip():
                        table_lines.append(lines[index])
                        index += 1
                    table = self._markdown_table(
                        table_lines, order=table_order, page_number=page_number
                    )
                    table_order += 1
                    if table is not None:
                        tables.append(table)
                        block = ParsedBlock(
                            kind="table",
                            text=table.text,
                            order=block_order,
                            page_number=page_number,
                        )
                        block_order += 1
                        blocks.append(block)
                        page_blocks.append(block)
                    continue

                if line:
                    paragraph_lines.append(line)
                else:
                    flush_paragraph()
                index += 1
            flush_paragraph()

            self._append_chunk_tables(
                raw_chunk, page_number, tables, blocks, page_blocks, table_order
            )
            page_text = "\n\n".join(block.text for block in page_blocks if block.text)
            if page_text:
                pages.append(
                    ParsedPage(page_number=page_number, text=page_text, blocks=page_blocks)
                )

        headings_title = next((h.text for h in headings if h.level == 1), None)
        discovered_abstract = next(
            (
                "\n\n".join(section["paragraphs"])
                for section in section_values
                if section["title"].lower() == "abstract" and section["paragraphs"]
            ),
            None,
        )
        discovered = DocumentMetadata(title=headings_title, abstract=discovered_abstract)
        final_metadata = _merge_metadata(discovered, supplied_metadata)
        sections = [
            ParsedSection.model_validate(section)
            for section in section_values
            if section["paragraphs"]
        ]
        full_text = "\n\n".join(
            paragraph for section in sections for paragraph in section.paragraphs if paragraph
        )
        warnings = _warnings_for(final_metadata, sections)
        if not full_text:
            warnings.append("no_text")
        return ParsedDocument(
            source_kind=ParsedSourceKind.PDF,
            checksum=checksum,
            metadata=final_metadata,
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
    def _remove_images(markdown: str) -> str:
        text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", markdown)
        text = re.sub(r"<img\b[^>]*>", "", text, flags=re.IGNORECASE)
        return text

    @staticmethod
    def _is_table_start(lines: list[str], index: int) -> bool:
        if index + 1 >= len(lines):
            return False
        header = lines[index].strip()
        separator = lines[index + 1].strip()
        return (
            "|" in header
            and "|" in separator
            and bool(re.search(r"\|?\s*:?-{3,}:?\s*(\||$)", separator))
        )

    @staticmethod
    def _markdown_table(lines: list[str], *, order: int, page_number: int) -> ParsedTable | None:
        rows: list[list[str]] = []
        for line in lines:
            if re.fullmatch(r"\s*\|?\s*:?-{3,}:?(\s*\|\s*:?-{3,}:?)+\s*\|?\s*", line):
                continue
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            if any(cells):
                rows.append(cells)
        return ParsedTable(rows=rows, order=order, page_number=page_number) if rows else None

    @classmethod
    def _append_chunk_tables(
        cls,
        chunk: Mapping[str, Any] | None,
        page_number: int,
        tables: list[ParsedTable],
        blocks: list[ParsedBlock],
        page_blocks: list[ParsedBlock],
        table_order: int,
    ) -> None:
        if not chunk or not isinstance(chunk.get("tables"), (list, tuple)):
            return
        for value_index, value in enumerate(chunk["tables"]):
            rows: list[list[str]] = []
            if isinstance(value, Mapping):
                raw_rows = value.get("rows") or value.get("data") or []
                if isinstance(raw_rows, (list, tuple)):
                    rows = [
                        [str(cell).strip() for cell in row]
                        for row in raw_rows
                        if isinstance(row, (list, tuple))
                    ]
            elif isinstance(value, (list, tuple)):
                rows = [
                    [str(cell).strip() for cell in row]
                    for row in value
                    if isinstance(row, (list, tuple))
                ]
            if not rows:
                continue
            table = ParsedTable(rows=rows, order=table_order + value_index, page_number=page_number)
            tables.append(table)
            order = len(blocks)
            block = ParsedBlock(kind="table", text=table.text, order=order, page_number=page_number)
            blocks.append(block)
            page_blocks.append(block)
