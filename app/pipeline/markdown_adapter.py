from __future__ import annotations

import re


class MarkdownSectionParser:
    """Parses raw Markdown from PyMuPDF4LLM into structured academic sections.

    Produces output matching:
    [
        {
            "title": str,
            "paragraphs": list[str]
        },
        ...
    ]
    Excludes reference/bibliography sections and cleans tables/markup.
    """

    REFERENCE_PATTERNS = re.compile(
        r"^(references|bibliography|literature cited|works cited|reference list)\b",
        re.IGNORECASE,
    )
    HEADING_PATTERN = re.compile(r"^(#{1,4})\s+(.+)$")

    @classmethod
    def clean_text(cls, text: str) -> str:
        """Strip markdown links, bold, italics, and normalize whitespace."""
        if not text:
            return ""
        # Remove images ![alt](url)
        text = re.sub(r"!\[.*?\]\(.*?\)", "", text)
        # Convert links [text](url) -> text
        text = re.sub(r"\[(.*?)\]\(.*?\)", r"\1", text)
        # Remove bold/italic markers
        text = re.sub(r"[*_]{1,3}(.*?)[*_]{1,3}", r"\1", text)
        # Remove inline code `code`
        text = re.sub(r"`([^`]+)`", r"\1", text)
        # Normalize whitespace
        text = re.sub(r"\s+", " ", text)
        return text.strip()

    @classmethod
    def is_reference_heading(cls, title: str) -> bool:
        """Check if a heading corresponds to references or bibliography."""
        cleaned = re.sub(r"^[\d\.\s]+", "", title).strip()
        return bool(cls.REFERENCE_PATTERNS.match(cleaned))

    @classmethod
    def parse_markdown_sections(cls, markdown_text: str) -> list[dict[str, list[str] | str]]:
        """Parse full markdown document into list of academic sections."""
        if not markdown_text or not markdown_text.strip():
            return []

        lines = markdown_text.splitlines()
        sections: list[dict[str, list[str] | str]] = []

        current_title: str | None = None
        current_paras: list[str] = []
        is_in_references = False
        paragraph_buffer: list[str] = []

        def flush_paragraph():
            if paragraph_buffer:
                raw_p = "\n".join(paragraph_buffer)
                cleaned = cls.clean_text(raw_p)
                # Ignore table lines or very short texts
                if not raw_p.strip().startswith("|") and len(cleaned) > 20:
                    current_paras.append(cleaned)
                paragraph_buffer.clear()

        def flush_section():
            flush_paragraph()
            if current_title and current_paras and not is_in_references:
                sections.append(
                    {
                        "title": current_title,
                        "paragraphs": list(current_paras),
                    }
                )
            current_paras.clear()

        for line in lines:
            line_stripped = line.strip()

            # Check heading
            # Also handle potential "# # Heading" pymupdf4llm artifact
            heading_match = cls.HEADING_PATTERN.match(line_stripped)
            if not heading_match and line_stripped.startswith("#"):
                # Clean extra '#' and spaces
                cleaned_line = re.sub(r"^[#\s]+", "# ", line_stripped)
                heading_match = cls.HEADING_PATTERN.match(cleaned_line)

            if heading_match:
                flush_section()
                raw_title = heading_match.group(2).strip()
                # Clean nested '#' if present
                raw_title = re.sub(r"^[#\s]+", "", raw_title).strip()
                current_title = cls.clean_text(raw_title)

                if cls.is_reference_heading(current_title):
                    is_in_references = True
                else:
                    is_in_references = False
                continue

            # If inside references section, ignore lines
            if is_in_references:
                continue

            # Blank line signifies paragraph boundary
            if not line_stripped:
                flush_paragraph()
            else:
                # Ignore markdown horizontal rules or table separators
                if line_stripped in ("---", "***", "___") or re.match(
                    r"^\|?[\s\-:|]+\|?$", line_stripped
                ):
                    flush_paragraph()
                    continue
                paragraph_buffer.append(line_stripped)

        flush_section()

        # Fallback: If no sections or headings detected, capture all paragraphs as "Main Content"
        if not sections:
            all_paras = []
            raw_blocks = re.split(r"\n\s*\n", markdown_text)
            for block in raw_blocks:
                # Skip table blocks
                if block.strip().startswith("|"):
                    continue
                cleaned = cls.clean_text(block)
                if len(cleaned) > 30:
                    all_paras.append(cleaned)

            if all_paras:
                sections.append(
                    {
                        "title": "Main Content",
                        "paragraphs": all_paras,
                    }
                )

        return sections


class MarkdownToTeiXml:
    """Converts PyMuPDF4LLM Markdown into standard academic TEI-XML format.

    Ensures 100% unified XML raw storage across Cloudinary and zero mismatch
    with Member 3 (Style Miner / NLP model) pipeline.
    """

    @classmethod
    def map_section_div_type(cls, title: str) -> str:
        t = title.lower()
        if re.search(r"abstract", t):
            return "abstract"
        if re.search(r"intro|motivation|problem", t):
            return "intro"
        if re.search(r"background|related|prior|literature", t):
            return "background"
        if re.search(r"method|material|approach|framework|system|model|experiment", t):
            return "methods"
        if re.search(r"result|finding|evaluation|performance", t):
            return "results"
        if re.search(r"discuss|implication|limitation", t):
            return "discussion"
        if re.search(r"concl|summary|future", t):
            return "conclusion"
        return "body"

    @classmethod
    def convert_markdown_to_tei_xml(
        cls,
        markdown_text: str,
        title: str | None = None,
        doi: str | None = None,
        year: int | None = None,
        sections: list[dict[str, list[str] | str]] | None = None,
    ) -> bytes:
        """Takes Markdown text from PyMuPDF4LLM and generates valid, well-formed TEI-XML."""
        import html

        if sections is None:
            sections = MarkdownSectionParser.parse_markdown_sections(markdown_text)

        clean_title = html.escape((title or "Research Article").strip())
        clean_doi = html.escape((doi or "").strip())
        y_str = str(year) if year else "2024"

        xml_lines = [
            '<?xml version="1.0" encoding="UTF-8"?>',
            '<TEI xmlns="http://www.tei-c.org/ns/1.0">',
            "    <teiHeader>",
            "        <fileDesc>",
            "            <titleStmt>",
            f"                <title level=\"a\" type=\"main\">{clean_title}</title>",
            "            </titleStmt>",
            "            <publicationStmt>",
            f"                <date>{y_str}</date>",
            f"                <idno type=\"DOI\">{clean_doi}</idno>",
            "            </publicationStmt>",
            "        </fileDesc>",
            "    </teiHeader>",
            "    <text>",
            "        <body>",
        ]

        if not sections:
            xml_lines.append('            <div type="intro">')
            xml_lines.append("                <head>1. Introduction</head>")
            xml_lines.append(f"                <p>{clean_title}</p>")
            xml_lines.append("            </div>")
        else:
            for sec in sections:
                orig_title = str(sec.get("title", ""))
                div_type = cls.map_section_div_type(orig_title)
                safe_title = html.escape(orig_title.strip() or "Section")
                xml_lines.append(f'            <div type="{div_type}">')
                xml_lines.append(f"                <head>{safe_title}</head>")
                paras = sec.get("paragraphs", [])
                if isinstance(paras, list):
                    for p in paras:
                        clean_p = html.escape(str(p).strip())
                        if len(clean_p) > 10:
                            xml_lines.append(f"                <p>{clean_p}</p>")
                xml_lines.append("            </div>")

        xml_lines.append("        </body>")
        xml_lines.append("    </text>")
        xml_lines.append("</TEI>")

        return "\n".join(xml_lines).encode("utf-8")

