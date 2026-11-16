from __future__ import annotations

import logging
import os
import tempfile
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, HTTPException, UploadFile, status

from app.parser import parse_pdf_file
from app.schemas import PdfParseResponse

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("pdf_parser.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting PyMuPDF4LLM PDF Parser Service...")
    yield
    logger.info("Shutting down PyMuPDF4LLM PDF Parser Service...")


app = FastAPI(
    title="PyMuPDF4LLM PDF Parser Microservice",
    version="1.0.0",
    description="Internal microservice to parse academic and research PDFs into structured Markdown using PyMuPDF4LLM.",
    lifespan=lifespan,
)


@app.get("/health", summary="Health Check")
async def health_check() -> dict[str, str]:
    """Return 200 OK with service status."""
    return {"status": "ok", "service": "pdf-parser"}


@app.post(
    "/parse",
    response_model=PdfParseResponse,
    summary="Parse PDF into Markdown",
    status_code=status.HTTP_200_OK,
)
async def parse_pdf(file: UploadFile = File(...)) -> PdfParseResponse:
    """Parse an uploaded PDF file and return structured Markdown and page chunks.

    Temporary files are strictly deleted in all cases in a finally block.
    """
    filename = file.filename or "document.pdf"
    if not filename.lower().endswith(".pdf") and file.content_type != "application/pdf":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File '{filename}' is not a valid PDF document.",
        )

    temp_fd, temp_path = tempfile.mkstemp(suffix=".pdf", prefix="parser_")
    try:
        with os.fdopen(temp_fd, "wb") as f:
            while chunk := await file.read(1024 * 1024):
                f.write(chunk)

        file_size = os.path.getsize(temp_path)
        if file_size == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Uploaded file '{filename}' is empty.",
            )

        logger.info("Parsing file '%s' (size: %d bytes)", filename, file_size)
        return parse_pdf_file(temp_path=temp_path, filename=filename)

    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Failed to parse PDF '%s': %s", filename, e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error parsing PDF file: {e}",
        ) from e
    finally:
        if os.path.exists(temp_path):
            try:
                os.remove(temp_path)
                logger.debug("Removed temporary file: %s", temp_path)
            except OSError as cleanup_err:
                logger.warning("Failed to remove temporary file %s: %s", temp_path, cleanup_err)
