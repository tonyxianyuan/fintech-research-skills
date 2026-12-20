"""Shared synthetic fixtures and helpers for Stock Comparison tests.

All datasets in this module are synthetic and deterministic. No network or
market data source is used anywhere in the test suite.
"""
from __future__ import annotations

import copy
import csv
import importlib.util
import json
import pathlib
import sys
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "examples" / "stock-comparison"

for entry in (
    ROOT / "skills" / "financial-calculator" / "scripts",
    ROOT / "skills" / "financial-statement-analyzer" / "scripts",
    ROOT / "skills" / "stock-comparison" / "scripts",
):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

# Reuse the repository's dependency-free XLSX writer from the FSA test helpers.
_HELPERS_PATH = ROOT / "tests" / "fsa" / "helpers.py"
_spec = importlib.util.spec_from_file_location("fsa_test_helpers", _HELPERS_PATH)
assert _spec is not None and _spec.loader is not None
_fsa_helpers = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_fsa_helpers)
write_xlsx = _fsa_helpers.write_xlsx

DEFAULT_DATES = [
    "2025-01-02", "2025-01-03", "2025-01-06", "2025-01-07",
    "2025-01-08", "2025-01-09", "2025-01-10",
]


def _round(value: float) -> float:
    return round(float(value), 4)


def _period_values(
    *,
    revenue: float,
    cost_ratio: float,
    operating_income: float,
    interest_expense: float,
    tax_expense: float,
    net_income: float,
    eps: float,
    assets: float,
    equity: float,
    debt: float,
    cash: float,
    ocf: float,
    capex: float,
    da: float,
    current_assets_ratio: float = 0.55,
    current_liabilities_ratio: float = 0.17,
    inventory_ratio: float = 0.1,
    receivables_ratio: float = 0.15,
) -> dict[str, dict[str, float]]:
    cost = _round(revenue * cost_ratio)
    gross = _round(revenue - cost)
    income_before_tax = _round(operating_income - interest_expense)
    short_term_debt = _round(debt * 0.2)
    long_term_debt = _round(debt - short_term_debt)
    current_assets = _round(assets * current_assets_ratio)
    current_liabilities = _round(assets * current_liabilities_ratio)
    inventory = _round(assets * inventory_ratio)
    receivables = _round(assets * receivables_ratio)
    total_liabilities = _round(assets - equity)
    accounts_payable = _round(current_liabilities * 0.7)
    investing = _round(-(capex + 20.0))
    financing = -10.0
    net_change = _round(ocf + investing + financing)
    beginning = _round(cash - net_change)
    return {
        "income_statement": {
            "revenue": revenue,
            "cost_of_revenue": cost,
            "gross_profit": gross,
            "operating_income": operating_income,
            "interest_expense": interest_expense,
            "income_before_tax": income_before_tax,
            "income_tax_expense": tax_expense,
            "net_income": net_income,
            "basic_eps": eps,
        },
        "balance_sheet": {
            "cash_and_cash_equivalents": cash,
            "accounts_receivable": receivables,
            "inventory": inventory,
            "current_assets": current_assets,
            "total_assets": assets,
            "accounts_payable": accounts_payable,
            "short_term_debt": short_term_debt,
            "long_term_debt": long_term_debt,
            "total_debt": debt,
            "current_liabilities": current_liabilities,
            "total_liabilities": total_liabilities,
            "equity_attributable_to_owners": equity,
            "total_equity": equity,
        },
        "cash_flow": {
            "operating_cash_flow": ocf,
            "investing_cash_flow": investing,
            "financing_cash_flow": financing,
            "capital_expenditure": capex,
            "depreciation_and_amortization": da,
            "net_change_in_cash": net_change,
            "cash_beginning_of_period": beginning,
            "cash_end_of_period": cash,
        },
    }


def base_payload(
    *,
    company_name: str = "Alpha Test Inc.",
    currency: str = "USD",
    accounting_standard: str = "US GAAP",
    fiscal_year: int = 2025,
    fiscal_year_end: str = "12-31",
    prior_scale: float = 0.8,
    **overrides: Any,
) -> dict[str, Any]:
    """Build an internally consistent normalized payload for two fiscal years."""
    current = {
        "revenue": 1000.0, "cost_ratio": 0.6, "operating_income": 200.0,
        "interest_expense": 20.0, "tax_expense": 40.0, "net_income": 140.0,
        "eps": 1.4, "assets": 1000.0, "equity": 530.0, "debt": 350.0,
        "cash": 300.0, "ocf": 180.0, "capex": 50.0, "da": 40.0,
    }
    current.update(overrides)
    prior_args = {
        "revenue": current["revenue"] * prior_scale,
        "cost_ratio": current["cost_ratio"],
        "operating_income": current["operating_income"] * prior_scale,
        "interest_expense": current["interest_expense"] * prior_scale,
        "tax_expense": current["tax_expense"] * prior_scale,
        "net_income": current["net_income"] * prior_scale,
        "eps": current["eps"] * prior_scale,
        "assets": current["assets"] * prior_scale,
        "equity": current["equity"] * prior_scale,
        "debt": current["debt"] * prior_scale,
        "cash": current["cash"] * prior_scale,
        "ocf": current["ocf"] * prior_scale,
        "capex": current["capex"] * prior_scale,
        "da": current["da"] * prior_scale,
        "current_assets_ratio": current.get("current_assets_ratio", 0.55),
        "current_liabilities_ratio": current.get("current_liabilities_ratio", 0.17),
        "inventory_ratio": current.get("inventory_ratio", 0.1),
        "receivables_ratio": current.get("receivables_ratio", 0.15),
    }
    clean_current = {
        key: current[key] for key in (
            "revenue", "cost_ratio", "operating_income", "interest_expense", "tax_expense",
            "net_income", "eps", "assets", "equity", "debt", "cash", "ocf", "capex", "da",
        )
    }
    for ratio_key in ("current_assets_ratio", "current_liabilities_ratio", "inventory_ratio", "receivables_ratio"):
        if ratio_key in current:
            clean_current[ratio_key] = current[ratio_key]
    current_values = _period_values(**clean_current)
    prior_values = _period_values(**{**prior_args, **{k: v for k, v in clean_current.items() if k.endswith("_ratio")}})

    current_id = f"FY{fiscal_year}"
    prior_id = f"FY{fiscal_year - 1}"
    periods = [
        {
            "id": current_id, "fiscal_year": fiscal_year, "period_type": "annual",
            "end_date": f"{fiscal_year}-{fiscal_year_end}", "is_calendar_year": fiscal_year_end == "12-31",
        },
        {
            "id": prior_id, "fiscal_year": fiscal_year - 1, "period_type": "annual",
            "end_date": f"{fiscal_year - 1}-{fiscal_year_end}", "is_calendar_year": fiscal_year_end == "12-31",
        },
    ]
    statements: dict[str, Any] = {}
    for statement_type in ("income_statement", "balance_sheet", "cash_flow"):
        statements[statement_type] = {
            "periods": [current_id, prior_id],
            "currency": currency,
            "fields": {
                field: {"values": {current_id: current_values[statement_type][field], prior_id: prior_values[statement_type][field]}}
                for field in current_values[statement_type]
            },
        }
    return {
        "company": {
            "name": company_name,
            "accounting_standard": accounting_standard,
            "reporting_currency": currency,
        },
        "periods": periods,
        "statements": statements,
    }


def set_field(
    payload: dict[str, Any],
    statement: str,
    field: str,
    *,
    current: float | None = None,
    prior: float | None = None,
    period_ids: tuple[str, str] | None = None,
) -> dict[str, Any]:
    """Mutate one normalized payload field and return the payload."""
    ids = period_ids or ("FY2025", "FY2024")
    fields = payload["statements"][statement]["fields"]
    entry = fields.setdefault(field, {"values": {}})
    if current is not None:
        entry["values"][ids[0]] = current
    if prior is not None:
        entry["values"][ids[1]] = prior
    return payload


def remove_field(payload: dict[str, Any], statement: str, field: str) -> dict[str, Any]:
    payload["statements"][statement]["fields"].pop(field, None)
    return payload


def shift_periods(payload: dict[str, Any], years: int) -> dict[str, Any]:
    """Return a copy whose period ids and fiscal years are shifted by ``years``."""
    shifted = copy.deepcopy(payload)
    mapping: dict[str, str] = {}
    for period in shifted["periods"]:
        old_id = period["id"]
        old_year = int(period["fiscal_year"])
        new_year = old_year - years
        new_id = f"FY{new_year}"
        mapping[old_id] = new_id
        period["id"] = new_id
        period["fiscal_year"] = new_year
        if period.get("end_date"):
            period["end_date"] = f"{new_year}{period['end_date'][4:]}"
    for statement in shifted["statements"].values():
        statement["periods"] = [mapping[pid] for pid in statement["periods"]]
        for field_entry in statement["fields"].values():
            field_entry["values"] = {mapping[pid]: value for pid, value in field_entry["values"].items()}
    return shifted


def write_json_file(tmp_path: pathlib.Path, name: str, payload: Any) -> pathlib.Path:
    path = tmp_path / name
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def write_csv(path: pathlib.Path, headers: list[str], rows: list[dict[str, Any]]) -> pathlib.Path:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=headers, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    return path


def make_snapshot(**overrides: Any) -> dict[str, Any]:
    snapshot: dict[str, Any] = {
        "ticker": "AAA",
        "company_name": "Alpha Test Inc.",
        "market": "US",
        "observation_date": "2025-12-31",
        "price": 42.0,
        "currency": "USD",
        "shares_outstanding": 100.0,
        "share_class": "common",
        "source": "synthetic test snapshot",
        "data_timestamp": "2025-12-31T21:00:00Z",
    }
    snapshot.update(overrides)
    return snapshot


def price_rows(
    ticker: str = "AAA",
    closes: list[float] | None = None,
    *,
    dates: list[str] | None = None,
    currency: str = "USD",
    source: str = "synthetic test data",
    adjusted: list[float] | None = None,
    include_adjusted: bool = False,
    **extra: Any,
) -> list[dict[str, Any]]:
    closes = closes or [30.0, 31.0, 30.5, 32.0, 31.5, 32.5, 33.0]
    dates = dates or DEFAULT_DATES[: len(closes)]
    rows: list[dict[str, Any]] = []
    for index, (date, close) in enumerate(zip(dates, closes)):
        row: dict[str, Any] = {
            "date": date,
            "ticker": ticker,
            "close": close,
            "currency": currency,
            "source": source,
        }
        if include_adjusted:
            row["adjusted_close"] = adjusted[index] if adjusted else close - 0.2
        row.update(extra)
        rows.append(row)
    return rows


def benchmark_rows(
    closes: list[float] | None = None,
    *,
    ticker: str = "BMK1",
    dates: list[str] | None = None,
    currency: str = "USD",
    source: str = "synthetic test benchmark",
) -> list[dict[str, Any]]:
    closes = closes or [100.0, 101.0, 100.5, 102.0, 101.8, 103.0, 104.0]
    dates = dates or DEFAULT_DATES[: len(closes)]
    return [
        {"date": date, "ticker": ticker, "close": close, "currency": currency, "source": source}
        for date, close in zip(dates, closes)
    ]


def fx_rate(**overrides: Any) -> dict[str, Any]:
    record = {
        "source_currency": "HKD",
        "target_currency": "USD",
        "rate": 0.128,
        "rate_date": "2025-12-31",
        "source": "synthetic test rate",
    }
    record.update(overrides)
    return record


def compare_two(
    comparator,
    *,
    financial_data: dict[str, Any] | None = None,
    market_data: dict[str, Any] | None = None,
    companies: list[str] | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    return comparator.compare(
        companies or ["AAA", "BBB"],
        financial_data=financial_data,
        market_data=market_data,
        **kwargs,
    )
