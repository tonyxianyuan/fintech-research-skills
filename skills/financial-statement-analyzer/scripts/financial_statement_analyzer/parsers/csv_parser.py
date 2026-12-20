"""CSV parser producing one table named after the file."""
from __future__ import annotations

import csv
import pathlib
import re
from typing import Any

from ..models import DocumentParseError, ParsedDocument, ParsedTable
from ..normalization.currency import parse_numeric_cell

_NUMERIC_HINT_RE = re.compile(r"^[\s\(\[]*(?:US\$|HK\$|RMB|USD|HKD|CNY|¥|\$)?\s*[-+]?[\d,]+(?:\.\d+)?\s*[\)\]]?\s*$")
_DASH_CELLS = {"—", "–", "-"}


def _coerce_cell(cell: str) -> Any:
    text = cell.strip()
    if text == "":
        return None
    if text in _DASH_CELLS:
        return text
    if _NUMERIC_HINT_RE.match(text):
        value = parse_numeric_cell(text)
        if value is not None:
            return value
    return text


def parse_csv(file_path: str | pathlib.Path) -> ParsedDocument:
    path = pathlib.Path(file_path)
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        try:
            raw = path.read_text(encoding="gb18030")
        except (UnicodeDecodeError, OSError) as exc:
            raise DocumentParseError(
                f"Could not decode CSV file '{path.name}' as UTF-8 or GB18030: {exc}",
                code="csv_read_error",
                hint="Save the CSV with UTF-8 encoding.",
            ) from exc
    except OSError as exc:
        raise DocumentParseError(f"Could not read CSV file '{path.name}': {exc}", code="csv_read_error") from exc

    if not raw.strip():
        raise DocumentParseError(f"CSV file '{path.name}' is empty.", code="csv_read_error")

    sample = raw[:4096]
    delimiter = ","
    if sample.count("\t") > sample.count(",") and sample.count("\t") > sample.count(";"):
        delimiter = "\t"
    elif sample.count(";") > sample.count(","):
        delimiter = ";"

    try:
        reader = csv.reader(raw.splitlines(), delimiter=delimiter)
        rows = [[_coerce_cell(cell) for cell in row] for row in reader if any(cell.strip() for cell in row)]
    except csv.Error as exc:
        raise DocumentParseError(f"Could not parse CSV file '{path.name}': {exc}", code="csv_read_error") from exc

    return ParsedDocument(
        source_path=str(path),
        file_name=path.name,
        file_format="csv",
        tables=[ParsedTable(name=path.stem, rows=rows)],
        metadata={"file_format": "csv", "row_count": len(rows), "delimiter": delimiter},
        text_available=True,
    )
