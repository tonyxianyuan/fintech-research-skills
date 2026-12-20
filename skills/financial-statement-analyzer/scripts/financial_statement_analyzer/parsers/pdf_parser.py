"""PDF parser built on pypdf text extraction.

The parser extracts per-page text and line lists while preserving page numbers.
Image-only / scanned PDFs with no reliable text layer are rejected with an
explicit ``ocr_required`` status instead of being treated as missing financial
data.
"""
from __future__ import annotations

import logging
import pathlib
from typing import Any

from ..models import DocumentParseError, ParsedDocument, ParsedPage, UnsupportedDocumentError

# pypdf logs font-decoding warnings for many embedded fonts; those warnings do
# not affect extracted statement tables and would pollute the CLI JSON output.
logging.getLogger("pypdf").setLevel(logging.ERROR)


def _import_pypdf():
    try:
        import pypdf  # noqa: WPS433 (optional runtime dependency)
    except ImportError as exc:  # pragma: no cover - depends on environment
        raise DocumentParseError(
            "Reading PDF files requires the 'pypdf' package.",
            code="missing_pdf_dependency",
            hint="Install the declared dependency with: python -m pip install -r requirements.txt",
        ) from exc
    return pypdf


def assess_text_layer(pages: list[ParsedPage]) -> dict[str, Any]:
    """Decide whether a PDF has a usable text layer.

    A mostly scanned document with a text cover page is not reliable: for
    multi-page documents at least two pages carrying meaningful text are
    required, in addition to a minimum total character count and a 10% page
    ratio.
    """
    total = len(pages)
    pages_with_text = sum(1 for page in pages if len(page.text.strip()) >= 20)
    total_chars = sum(len(page.text.strip()) for page in pages)
    minimum_pages = max(1, int(0.1 * total))
    if total > 1:
        minimum_pages = max(2, minimum_pages)
    reliable = (
        total > 0
        and pages_with_text >= minimum_pages
        and total_chars >= 200
    )
    return {
        "page_count": total,
        "pages_with_text": pages_with_text,
        "total_characters": total_chars,
        "reliable_text_layer": reliable,
    }


def parse_pdf(file_path: str | pathlib.Path) -> ParsedDocument:
    pypdf = _import_pypdf()
    path = pathlib.Path(file_path)
    try:
        reader = pypdf.PdfReader(str(path))
    except Exception as exc:  # pypdf raises several error types
        raise DocumentParseError(
            f"Could not read PDF '{path.name}': {exc}",
            code="pdf_read_error",
            hint="The file may be corrupt, encrypted or not a PDF.",
        ) from exc

    pages: list[ParsedPage] = []
    failed_pages: list[int] = []
    for index, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception:  # keep other pages usable; record the failure explicitly
            text = ""
            failed_pages.append(index)
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        pages.append(ParsedPage(number=index, text=text, lines=lines))

    if not pages:
        raise DocumentParseError(
            f"PDF '{path.name}' contains no pages.",
            code="empty_pdf",
        )

    text_info = assess_text_layer(pages)
    if not text_info["reliable_text_layer"]:
        raise UnsupportedDocumentError(
            f"PDF '{path.name}' has no reliable extractable text layer "
            f"({text_info['pages_with_text']} of {text_info['page_count']} pages contain text); OCR is required.",
            code="ocr_required",
            hint="Run OCR on the scan to create a text-based PDF, then re-run the analyzer. No values were extracted.",
            details=text_info,
        )

    metadata: dict[str, Any] = {
        "file_format": "pdf",
        "page_count": len(pages),
        "text_extraction": {
            "available": True,
            "method": "pypdf text extraction",
            "pages_with_text": text_info["pages_with_text"],
            "failed_pages": failed_pages,
        },
        "pdf_metadata": {str(key): str(value) for key, value in (reader.metadata or {}).items()},
    }
    return ParsedDocument(
        source_path=str(path),
        file_name=path.name,
        file_format="pdf",
        pages=pages,
        metadata=metadata,
        text_available=True,
    )
