"""Compare the legacy GROBID path with the desktop PyMuPDF4LLM path.

Usage:
    python scripts/benchmark_parsers.py paper-1.pdf paper-2.pdf --output report.json

The benchmark is intentionally opt-in and never runs as part of the desktop
runtime. It records feature-level differences instead of pretending that
PyMuPDF4LLM reproduces scholarly metadata extraction one-for-one.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import tracemalloc
from pathlib import Path

from app.pipeline.grobid_client import GrobidClient
from app.pipeline.parsers import ParsedDocument, PyMuPDF4LLMParser, XmlDocumentParser


def _features(document: ParsedDocument) -> dict:
    return {
        "title": document.metadata.title,
        "abstract": bool(document.metadata.abstract),
        "section_hierarchy": [section.title for section in document.sections],
        "tables": len(document.tables),
        "references": len(document.references),
        "equations": None,
        "pages": len(document.pages),
        "text_chars": len(document.full_text),
        "warnings": document.warnings,
    }


def _measure(label: str, operation) -> dict:
    tracemalloc.start()
    started = time.perf_counter()
    try:
        document = operation()
        error = None
    except Exception as exc:  # benchmark must record failures, not hide them
        document = None
        error = f"{type(exc).__name__}: {exc}"
    duration = time.perf_counter() - started
    _current, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return {
        "parser": label,
        "processing_time_seconds": round(duration, 6),
        "peak_memory_bytes": peak,
        "features": _features(document) if document else None,
        "failure_reason": error,
    }


def benchmark(path: Path, grobid_url: str | None) -> dict:
    raw = path.read_bytes()
    results = [_measure("pymupdf4llm", lambda: PyMuPDF4LLMParser().parse(raw))]
    if grobid_url:
        grobid = GrobidClient(base_url=grobid_url)

        def legacy_parse():
            tei_xml = grobid.parse_pdf_sync(raw)
            return XmlDocumentParser().parse(tei_xml)

        results.append(_measure("grobid", legacy_parse))
    return {"input": str(path), "bytes": len(raw), "results": results}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("inputs", nargs="+", type=Path)
    parser.add_argument("--grobid-url", default=None)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    report = [benchmark(path, args.grobid_url) for path in args.inputs]
    payload = json.dumps(report, indent=2, ensure_ascii=False)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload + "\n", encoding="utf-8")
    else:
        sys.stdout.write(payload + "\n")


if __name__ == "__main__":
    main()
