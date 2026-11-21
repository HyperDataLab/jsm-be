from __future__ import annotations

from pydantic import BaseModel, Field


class PageChunk(BaseModel):
    page: int = Field(description="1-based page number")
    text: str = Field(description="Markdown extracted from this page")


class PdfMetadata(BaseModel):
    title: str | None = None
    author: str | None = None
    page_count: int = 0


class PdfParseResponse(BaseModel):
    filename: str
    markdown: str = Field(description="Full concatenated markdown document")
    pages: list[PageChunk] = Field(default_factory=list)
    metadata: PdfMetadata = Field(default_factory=PdfMetadata)
