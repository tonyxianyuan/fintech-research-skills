"""Shared helpers for the Financial Statement Analyzer tests."""
from __future__ import annotations

import json
import pathlib
import sys
import xml.sax.saxutils as saxutils
import zipfile
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures"
GOLDEN = ROOT / "tests" / "golden"

for entry in (
    ROOT / "skills" / "financial-calculator" / "scripts",
    ROOT / "skills" / "financial-statement-analyzer" / "scripts",
):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))


def write_json(directory: pathlib.Path, name: str, payload: Any) -> pathlib.Path:
    path = directory / name
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def normalized_payload(
    *,
    company: dict[str, Any] | None = None,
    periods: tuple[int, ...] = (2025, 2024),
    income: dict[str, dict[str, float]] | None = None,
    balance: dict[str, dict[str, float]] | None = None,
    cash: dict[str, dict[str, float]] | None = None,
    currency: str = "USD",
    unit_scale: float = 1.0,
    reporting_unit: str = "units",
) -> dict[str, Any]:
    period_list = [
        {
            "id": f"FY{year}", "fiscal_year": year, "period_type": "annual",
            "end_date": f"{year}-12-31", "is_calendar_year": True,
        }
        for year in periods
    ]
    statements: dict[str, Any] = {}
    for statement_type, fields in (
        ("income_statement", income), ("balance_sheet", balance), ("cash_flow", cash),
    ):
        if fields is None:
            continue
        statements[statement_type] = {
            "periods": [period["id"] for period in period_list],
            "currency": currency,
            "unit_scale": unit_scale,
            "reporting_unit": reporting_unit,
            "fields": {name: {"values": dict(values)} for name, values in fields.items()},
        }
    company_payload = {
        "name": "Test Company Inc.", "accounting_standard": "US GAAP", "reporting_currency": currency,
    }
    if company:
        company_payload.update(company)
    return {"company": company_payload, "periods": period_list, "statements": statements}


# Base scenario used by ratio / trend / anomaly tests (USD, units = 1).
BASE_INCOME: dict[str, dict[str, float]] = {
    "revenue": {"FY2025": 1000.0, "FY2024": 800.0},
    "cost_of_revenue": {"FY2025": 600.0, "FY2024": 500.0},
    "gross_profit": {"FY2025": 400.0, "FY2024": 300.0},
    "operating_income": {"FY2025": 200.0, "FY2024": 120.0},
    "interest_expense": {"FY2025": 20.0, "FY2024": 15.0},
    "income_before_tax": {"FY2025": 180.0, "FY2024": 105.0},
    "income_tax_expense": {"FY2025": 40.0, "FY2024": 25.0},
    "net_income": {"FY2025": 140.0, "FY2024": 80.0},
    "basic_eps": {"FY2025": 1.40, "FY2024": 0.80},
}
BASE_BALANCE: dict[str, dict[str, float]] = {
    "cash_and_cash_equivalents": {"FY2025": 300.0, "FY2024": 250.0},
    "accounts_receivable": {"FY2025": 150.0, "FY2024": 120.0},
    "inventory": {"FY2025": 100.0, "FY2024": 90.0},
    "current_assets": {"FY2025": 550.0, "FY2024": 460.0},
    "total_assets": {"FY2025": 1000.0, "FY2024": 860.0},
    "accounts_payable": {"FY2025": 120.0, "FY2024": 100.0},
    "short_term_debt": {"FY2025": 50.0, "FY2024": 40.0},
    "long_term_debt": {"FY2025": 300.0, "FY2024": 250.0},
    "total_debt": {"FY2025": 350.0, "FY2024": 290.0},
    "current_liabilities": {"FY2025": 170.0, "FY2024": 140.0},
    "total_liabilities": {"FY2025": 470.0, "FY2024": 390.0},
    "total_equity": {"FY2025": 530.0, "FY2024": 470.0},
}
BASE_CASH: dict[str, dict[str, float]] = {
    "operating_cash_flow": {"FY2025": 180.0, "FY2024": 150.0},
    "investing_cash_flow": {"FY2025": -70.0, "FY2024": -60.0},
    "financing_cash_flow": {"FY2025": -40.0, "FY2024": -30.0},
    "capital_expenditure": {"FY2025": 50.0, "FY2024": 45.0},
    "net_change_in_cash": {"FY2025": 70.0, "FY2024": 60.0},
    "cash_beginning_of_period": {"FY2025": 230.0, "FY2024": 170.0},
    "cash_end_of_period": {"FY2025": 300.0, "FY2024": 230.0},
}


def base_payload(**overrides: Any) -> dict[str, Any]:
    income = {name: dict(values) for name, values in BASE_INCOME.items()}
    balance = {name: dict(values) for name, values in BASE_BALANCE.items()}
    cash = {name: dict(values) for name, values in BASE_CASH.items()}
    income.update(overrides.pop("income", {}))
    balance.update(overrides.pop("balance", {}))
    cash.update(overrides.pop("cash", {}))
    return normalized_payload(income=income, balance=balance, cash=cash, **overrides)


# ---------------------------------------------------------------------------
# Minimal XLSX writer (no third-party dependency) for parser tests
# ---------------------------------------------------------------------------

def _col_letter(index: int) -> str:
    letters = ""
    index += 1
    while index:
        index, remainder = divmod(index - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters


def _cell_xml(ref: str, value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return f'<c r="{ref}" t="b"><v>{1 if value else 0}</v></c>'
    if isinstance(value, (int, float)):
        return f'<c r="{ref}"><v>{value}</v></c>'
    text = saxutils.escape(str(value))
    return f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">{text}</t></is></c>'


def write_xlsx(path: pathlib.Path, sheets: dict[str, list[list[Any]]]) -> pathlib.Path:
    sheet_names = list(sheets.keys())
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="xml" ContentType="application/xml"/>'
            "</Types>",
        )
        sheet_entries = []
        rel_entries = []
        for index, name in enumerate(sheet_names, start=1):
            sheet_entries.append(
                f'<sheet name="{saxutils.escape(name)}" sheetId="{index}" r:id="rId{index}"/>'
            )
            rel_entries.append(
                f'<Relationship Id="rId{index}" '
                'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
                f'Target="worksheets/sheet{index}.xml"/>'
            )
            rows_xml = []
            for row_index, row in enumerate(sheets[name], start=1):
                cells = "".join(
                    _cell_xml(f"{_col_letter(col_index)}{row_index}", value)
                    for col_index, value in enumerate(row)
                )
                rows_xml.append(f'<row r="{row_index}">{cells}</row>')
            archive.writestr(
                f"xl/worksheets/sheet{index}.xml",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                f'<sheetData>{"".join(rows_xml)}</sheetData></worksheet>',
            )
        archive.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f'<sheets>{"".join(sheet_entries)}</sheets></workbook>',
        )
        archive.writestr(
            "xl/_rels/workbook.xml.rels",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'{"".join(rel_entries)}</Relationships>',
        )
    return path
