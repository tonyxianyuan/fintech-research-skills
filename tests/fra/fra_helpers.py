"""Shared synthetic fixtures and helpers for Financial Research Assistant tests.

All datasets are synthetic and deterministic. No network or external market
data source is used anywhere in this test suite.
"""
from __future__ import annotations

import copy
import json
import pathlib
import sys
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "examples" / "financial-research-assistant"
DATA = EXAMPLES / "data"

for entry in (
    ROOT / "skills" / "financial-calculator" / "scripts",
    ROOT / "skills" / "financial-statement-analyzer" / "scripts",
    ROOT / "skills" / "stock-comparison" / "scripts",
    ROOT / "skills" / "financial-research-assistant" / "scripts",
):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

_SC_PATH = str(ROOT / "tests" / "sc")
if _SC_PATH not in sys.path:
    sys.path.insert(0, _SC_PATH)

from sc_helpers import (  # noqa: E402
    base_payload,
    benchmark_rows,
    fx_rate,
    make_snapshot,
    price_rows,
    remove_field,
    set_field,
    shift_periods,
    write_csv,
    write_json_file,
    write_xlsx,
)


def two_payloads() -> tuple[dict[str, Any], dict[str, Any]]:
    """Return two internally consistent synthetic company payloads."""
    p1 = base_payload(company_name="Alpha Test Inc.")
    p2 = base_payload(
        company_name="Beta Test Inc.",
        revenue=1500.0,
        operating_income=260.0,
        net_income=190.0,
        eps=1.9,
        assets=1600.0,
        equity=800.0,
        debt=520.0,
        cash=420.0,
        ocf=240.0,
        capex=70.0,
        da=55.0,
    )
    return p1, p2


def full_market_data(*, include_risk_free: bool = True) -> dict[str, Any]:
    """Synthetic market data for AAA and BBB (snapshots, prices, benchmark)."""
    market: dict[str, Any] = {
        "snapshots": {
            "AAA": make_snapshot(),
            "BBB": make_snapshot(ticker="BBB", company_name="Beta Test Inc.", price=20.0),
        },
        "prices": {
            "AAA": price_rows("AAA"),
            "BBB": price_rows("BBB"),
        },
        "benchmarks": {"AAA": benchmark_rows()},
    }
    if include_risk_free:
        market["risk_free_rate"] = 0.04
    return market


def comprehensive_plan(
    *,
    payloads: tuple[dict[str, Any], dict[str, Any]] | None = None,
    market: dict[str, Any] | None = None,
) -> dict[str, Any]:
    p1, p2 = payloads or two_payloads()
    return {
        "request_id": "test-comprehensive-001",
        "task_type": "comprehensive_research",
        "companies": [
            {"ticker": "AAA", "name": "Alpha Test Inc.", "market": "US", "financial_report": p1},
            {"ticker": "BBB", "name": "Beta Test Inc.", "market": "US", "financial_report": p2},
        ],
        "market_data": copy.deepcopy(market if market is not None else full_market_data()),
        "output": {"format": "markdown", "language": "en"},
    }


def comparison_plan(
    *,
    payloads: tuple[dict[str, Any], dict[str, Any]] | None = None,
    market: dict[str, Any] | None = None,
    analysis: dict[str, bool] | None = None,
) -> dict[str, Any]:
    p1, p2 = payloads or two_payloads()
    plan: dict[str, Any] = {
        "request_id": "test-comparison-001",
        "task_type": "company_comparison",
        "companies": [
            {"ticker": "AAA", "name": "Alpha Test Inc.", "market": "US", "financial_report": p1},
            {"ticker": "BBB", "name": "Beta Test Inc.", "market": "US", "financial_report": p2},
        ],
    }
    if market is not None:
        plan["market_data"] = copy.deepcopy(market)
    if analysis is not None:
        plan["analysis"] = copy.deepcopy(analysis)
    return plan


def historical_plan() -> dict[str, Any]:
    return {
        "request_id": "test-historical-001",
        "task_type": "historical_performance",
        "companies": ["AAA", "BBB"],
        "market_data": {
            "prices": {
                "AAA": price_rows("AAA"),
                "BBB": price_rows("BBB", closes=[20.0, 20.5, 20.1, 20.8, 20.6, 21.0, 21.2]),
            },
            "benchmarks": {"AAA": benchmark_rows()},
            "risk_free_rate": 0.04,
        },
        "output": {"format": "json", "language": "en"},
    }


def company_analysis_plan(payload: dict[str, Any] | None = None, **overrides: Any) -> dict[str, Any]:
    plan: dict[str, Any] = {
        "request_id": "test-analysis-001",
        "task_type": "company_analysis",
        "companies": [
            {"ticker": "AAA", "name": "Alpha Test Inc.", "market": "US",
             "financial_report": payload if payload is not None else base_payload()}
        ],
        "output": {"format": "markdown", "language": "en"},
    }
    plan.update(overrides)
    return plan


def incomplete_debt_workbook(tmp_path: pathlib.Path, name: str = "incomplete_debt.xlsx") -> pathlib.Path:
    """Synthetic workbook whose total_debt can only be derived from long_term_debt."""
    path = tmp_path / name
    write_xlsx(path, {
        "Income Statement": [
            ["Income Statement"], ["(in thousands)"], ["Year Ended December 31"],
            ["", "Note", "2025", "2024"],
            ["Revenue", "5", "1,000", "800"],
            ["Cost of sales", "", "(600)", "(480)"],
            ["Operating income", "", "200", "160"],
            ["Interest expense", "", "(20)", "(16)"],
            ["Income before income taxes", "", "180", "144"],
            ["Income tax expense", "", "(40)", "(32)"],
            ["Net income", "", "140", "112"],
            ["Basic EPS", "", "1.40", "1.12"],
        ],
        "Balance Sheet": [
            ["Balance Sheet"], ["USD thousands"], ["As of December 31"],
            ["", "Note", "2025", "2024"],
            ["Assets", "", "", ""],
            ["Current assets", "", "", ""],
            ["Cash and cash equivalents", "", "300", "240"],
            ["Accounts receivable, net", "", "150", "120"],
            ["Inventory", "", "100", "80"],
            ["Total current assets", "", "550", "440"],
            ["Property, plant and equipment, net", "", "450", "360"],
            ["Total assets", "", "1000", "800"],
            ["Liabilities and stockholders' equity", "", "", ""],
            ["Current liabilities", "", "", ""],
            ["Accounts payable", "", "120", "96"],
            ["Total current liabilities", "", "120", "96"],
            ["Long-term debt", "", "300", "240"],
            ["Total liabilities", "", "420", "336"],
            ["Stockholders' equity", "", "", ""],
            ["Total stockholders' equity", "", "580", "464"],
        ],
        "Cash Flow": [
            ["Consolidated Statements of Cash Flows"], ["USD thousands"], ["Year Ended December 31"],
            ["", "2025", "2024"],
            ["Net cash provided by operating activities", "", "180", "144"],
            ["Net cash used in investing activities", "", "(70)", "(56)"],
            ["Net cash used in financing activities", "", "(40)", "(32)"],
            ["Purchases of property and equipment", "", "(50)", "(40)"],
            ["Net increase in cash and cash equivalents", "", "70", "56"],
            ["Cash and cash equivalents at beginning of year", "", "230", "184"],
            ["Cash and cash equivalents at end of year", "", "300", "240"],
        ],
    })
    return path


def write_plan(path: pathlib.Path, plan: dict[str, Any]) -> pathlib.Path:
    path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def error_codes(result: dict[str, Any]) -> set[str]:
    return {str(item.get("code")) for item in result.get("errors") or [] if isinstance(item, dict)}


def verification_codes(result: dict[str, Any]) -> set[str]:
    verification = result.get("verification") if isinstance(result.get("verification"), dict) else {}
    return {str(item.get("code")) for item in verification.get("errors") or [] if isinstance(item, dict)}
