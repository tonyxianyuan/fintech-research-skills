"""JSON input parser.

Two JSON shapes are accepted:

1. Row-based statements (``rows`` + ``periods``) which go through the same
   mapping, validation and analysis pipeline as PDF/Excel/CSV input::

       {"statement": "income_statement", "company": "Example Inc.",
        "currency": "USD", "unit": "thousands", "periods": [2025, 2024],
        "rows": [{"label": "Revenue", "values": [1000, 900]},
                 {"label": "Net income", "values": [100, 80]}]}

   A list of such objects, or ``{"tables": [...]}``, is also accepted.

2. A pre-normalized payload with ``statements.<type>.fields.<field>.values``.
   It is validated and passed to the analysis stage without re-parsing.
"""
from __future__ import annotations

import json
import pathlib
from typing import Any

from ..models import DocumentParseError, InputValidationError, ParsedDocument, ParsedTable

_STATEMENT_ALIASES = {
    "income": "income_statement", "income_statement": "income_statement",
    "operations": "income_statement", "statement_of_operations": "income_statement",
    "balance": "balance_sheet", "balance_sheet": "balance_sheet",
    "financial_position": "balance_sheet", "statement_of_financial_position": "balance_sheet",
    "cash_flow": "cash_flow", "cashflow": "cash_flow", "cash_flow_statement": "cash_flow",
}


def normalize_statement_hint(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip().lower().replace(" ", "_").replace("-", "_")
    return _STATEMENT_ALIASES.get(text)


def _row_to_list(row: Any, periods: list[int] | None) -> list[Any]:
    if isinstance(row, (list, tuple)):
        return list(row)
    if not isinstance(row, dict):
        raise InputValidationError(
            "Each JSON row must be a list or an object with 'label' and 'values'.",
            code="invalid_json_input",
            details={"row": repr(row)[:200]},
        )
    label = row.get("label", row.get("item", row.get("field")))
    if "values" in row:
        values = row["values"]
        if isinstance(values, dict):
            if periods is None:
                raise InputValidationError(
                    "JSON row uses a 'values' object keyed by period; provide 'periods' to fix column order.",
                    code="invalid_json_input",
                )
            values = [values.get(str(year), values.get(year)) for year in periods]
        if not isinstance(values, (list, tuple)):
            raise InputValidationError("JSON row 'values' must be a list.", code="invalid_json_input")
        return [label, *values]
    if periods:
        return [label, *[row.get(str(year), row.get(year)) for year in periods]]
    raise InputValidationError(
        "JSON row object needs 'values' or period keys matching 'periods'.",
        code="invalid_json_input",
        details={"row": row},
    )


def _table_from_dict(item: dict[str, Any]) -> ParsedTable:
    statement = normalize_statement_hint(item.get("statement", item.get("statement_type")))
    if statement is None and item.get("statement") is not None:
        raise InputValidationError(
            f"Unknown statement type '{item.get('statement')}' in JSON input.",
            code="invalid_json_input",
            hint="Allowed: income_statement, balance_sheet, cash_flow.",
        )
    rows_in = item.get("rows")
    if not isinstance(rows_in, list):
        raise InputValidationError("JSON table requires a 'rows' list.", code="invalid_json_input")
    periods_raw = item.get("periods")
    periods: list[int] | None = None
    if periods_raw is not None:
        if not isinstance(periods_raw, list) or not periods_raw:
            raise InputValidationError("JSON 'periods' must be a non-empty list of years.", code="invalid_json_input")
        try:
            periods = [int(year) for year in periods_raw]
        except (TypeError, ValueError) as exc:
            raise InputValidationError("JSON 'periods' entries must be integers.", code="invalid_json_input") from exc
    rows = [_row_to_list(row, periods) for row in rows_in if row is not None]
    return ParsedTable(
        name=str(item.get("name") or statement or "json_table"),
        rows=rows,
        statement_hint=statement,
        periods_hint=periods,
        currency_hint=item.get("currency") or item.get("currency_code"),
        unit_hint=item.get("unit") or item.get("reporting_unit"),
        company_hint=item.get("company") or item.get("company_name"),
    )


def parse_json(file_path: str | pathlib.Path) -> ParsedDocument:
    path = pathlib.Path(file_path)
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (json.JSONDecodeError, UnicodeDecodeError, OSError) as exc:
        raise DocumentParseError(
            f"Could not read JSON file '{path.name}': {exc}",
            code="json_read_error",
        ) from exc

    if isinstance(payload, list):
        tables = [_table_from_dict(item) for item in payload if isinstance(item, dict)]
        if not tables:
            raise InputValidationError("JSON list input contains no statement tables.", code="invalid_json_input")
        return ParsedDocument(
            source_path=str(path), file_name=path.name, file_format="json", tables=tables,
            metadata={"file_format": "json"}, text_available=True,
        )

    if not isinstance(payload, dict):
        raise InputValidationError(
            "JSON input must be an object or a list of statement table objects.",
            code="invalid_json_input",
        )

    statements = payload.get("statements")
    if isinstance(statements, dict) and all(
        isinstance(value, dict) and ("fields" in value or "values" in value) for value in statements.values()
    ):
        return ParsedDocument(
            source_path=str(path), file_name=path.name, file_format="json",
            normalized_payload=payload, metadata={"file_format": "json"}, text_available=True,
        )

    if "tables" in payload and isinstance(payload["tables"], list):
        tables = [_table_from_dict(item) for item in payload["tables"] if isinstance(item, dict)]
        if not tables:
            raise InputValidationError("JSON 'tables' list contains no valid statement tables.", code="invalid_json_input")
        return ParsedDocument(
            source_path=str(path), file_name=path.name, file_format="json", tables=tables,
            metadata={"file_format": "json"}, text_available=True,
        )

    if "rows" in payload:
        table = _table_from_dict(payload)
        return ParsedDocument(
            source_path=str(path), file_name=path.name, file_format="json", tables=[table],
            metadata={"file_format": "json"}, text_available=True,
        )

    raise InputValidationError(
        "Unrecognized JSON input structure.",
        code="invalid_json_input",
        hint="Provide either row-based statement tables ('rows' + 'periods') or a normalized payload with 'statements'.",
    )
