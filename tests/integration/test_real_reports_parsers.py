"""Optional real-report PDF parser tests (local fixtures only)."""
from __future__ import annotations

import pytest

from conftest import FIXTURES

from financial_statement_analyzer import (
    FinancialStatementAnalyzer,
    UnsupportedDocumentError,
)
from financial_statement_analyzer.parsers.pdf_parser import parse_pdf

pytestmark = pytest.mark.real_reports


def test_pdf_parser_extracts_pages_with_numbers():
    document = parse_pdf(FIXTURES / "guardant" / "annual_report.pdf")
    assert document.file_format == "pdf"
    assert document.text_available is True
    assert len(document.pages) == 153
    assert document.pages[0].number == 1
    assert document.metadata["text_extraction"]["available"] is True
    # Page 103 of the PDF holds the consolidated statements of operations.
    page_103 = document.pages[102]
    assert page_103.number == 103
    assert any("consolidated statements of operations" in line.lower() for line in page_103.lines)
    assert "Revenue" in page_103.text and "982,021" in page_103.text


def test_mostly_scanned_pdf_with_text_cover_page_requires_ocr(tmp_path):
    pypdf = pytest.importorskip("pypdf")
    reader = pypdf.PdfReader(str(FIXTURES / "guardant" / "annual_report.pdf"))
    writer = pypdf.PdfWriter()
    writer.add_page(reader.pages[0])  # cover page with a real text layer
    for _ in range(9):
        writer.add_blank_page(width=612, height=792)
    target = tmp_path / "mostly_scan.pdf"
    with target.open("wb") as handle:
        writer.write(handle)

    with pytest.raises(UnsupportedDocumentError) as exc_info:
        parse_pdf(target)
    assert exc_info.value.code == "ocr_required"
    with pytest.raises(UnsupportedDocumentError) as exc_info:
        FinancialStatementAnalyzer().analyze(target)
    assert exc_info.value.code == "ocr_required"
