"""Parser dispatch and format detection."""
from __future__ import annotations

import pathlib
from typing import Any

from ..models import DocumentParseError, ParsedDocument, UnsupportedDocumentError

_EXTENSION_FORMATS = {
    ".pdf": "pdf",
    ".xlsx": "xlsx",
    ".xlsm": "xlsx",
    ".csv": "csv",
    ".json": "json",
    ".tsv": "csv",
}

_UNSUPPORTED_EXTENSIONS = {".xls": "legacy binary .xls workbooks are not supported; convert to .xlsx or CSV"}


def detect_file_format(file_path: str | pathlib.Path) -> str:
    suffix = pathlib.Path(file_path).suffix.lower()
    if suffix in _EXTENSION_FORMATS:
        return _EXTENSION_FORMATS[suffix]
    if suffix in _UNSUPPORTED_EXTENSIONS:
        raise UnsupportedDocumentError(
            f"Unsupported file format '{suffix}': {_UNSUPPORTED_EXTENSIONS[suffix]}.",
            code="unsupported_format",
            hint="Provide a PDF, .xlsx, .csv or .json financial statement file.",
        )
    raise UnsupportedDocumentError(
        f"Unsupported file format '{suffix or '(none)'}' for '{pathlib.Path(file_path).name}'.",
        code="unsupported_format",
        hint="Supported formats: PDF, Excel (.xlsx), CSV, JSON.",
    )


def read_document(file_path: str | pathlib.Path) -> ParsedDocument:
    """Parse a document into the format-neutral representation."""
    path = pathlib.Path(file_path)
    if not path.exists() or not path.is_file():
        raise DocumentParseError(
            f"Input file not found: '{path}'.",
            code="file_not_found",
            hint="Check the path passed to --input / analyze().",
        )
    file_format = detect_file_format(path)

    if file_format == "pdf":
        from .pdf_parser import parse_pdf

        return parse_pdf(path)
    if file_format == "xlsx":
        from .excel_parser import parse_xlsx

        return parse_xlsx(path)
    if file_format == "csv":
        from .csv_parser import parse_csv

        return parse_csv(path)
    from .json_parser import parse_json

    return parse_json(path)
