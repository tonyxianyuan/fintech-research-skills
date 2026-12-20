"""CLI behaviour tests for scripts/analyze.py."""
from __future__ import annotations

import io
import json
import os
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
CLI = ROOT / "skills" / "financial-statement-analyzer" / "scripts" / "analyze.py"


def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(CLI), *args],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=180,
    )


def test_cli_help():
    completed = _run("--help")
    assert completed.returncode == 0
    assert "--input" in completed.stdout
    assert "--format" in completed.stdout


def test_cli_json_output_for_csv(csv_files):
    completed = _run("--input", str(csv_files["income"]), "--company", "Demo Co")
    assert completed.returncode == 0, completed.stderr
    payload = json.loads(completed.stdout)
    assert payload["schema_version"] == "1.0"
    assert payload["status"] == "ok"
    assert payload["statements"]["income_statement"]["fields"]["revenue"]["values"]["FY2025"] == 1_000_000.0
    assert payload["company"]["name"] == "Demo Co"


def test_cli_markdown_output_to_file(tmp_path, single_statement_json, csv_files):
    # Build a multi-statement JSON table payload for a complete report.
    income_rows = [
        {"label": "Revenue", "values": [1000, 800]},
        {"label": "Cost of sales", "values": [-600, -500]},
        {"label": "Selling, general and administrative expenses", "values": [-200, -180]},
        {"label": "Operating income", "values": [200, 120]},
        {"label": "Net income", "values": [140, 80]},
    ]
    balance_rows = [
        {"label": "Cash and cash equivalents", "values": [300, 250]},
        {"label": "Accounts receivable, net", "values": [150, 120]},
        {"label": "Inventory", "values": [100, 90]},
        {"label": "Total current assets", "values": [550, 460]},
        {"label": "Total assets", "values": [1000, 860]},
        {"label": "Accounts payable", "values": [120, 100]},
        {"label": "Total current liabilities", "values": [170, 140]},
        {"label": "Long-term debt", "values": [300, 250]},
        {"label": "Total liabilities", "values": [470, 390]},
        {"label": "Total stockholders' equity", "values": [530, 470]},
    ]
    cash_rows = [
        {"label": "Net cash provided by operating activities", "values": [180, 150]},
        {"label": "Net cash used in investing activities", "values": [-70, -60]},
        {"label": "Net cash used in financing activities", "values": [-40, -30]},
        {"label": "Purchases of property and equipment", "values": [-50, -45]},
        {"label": "Net increase in cash and cash equivalents", "values": [70, 60]},
        {"label": "Cash and cash equivalents at beginning of year", "values": [230, 170]},
        {"label": "Cash and cash equivalents at end of year", "values": [300, 230]},
    ]
    payload = {
        "tables": [
            {"statement": "income_statement", "currency": "USD", "unit": "thousands", "periods": [2025, 2024], "rows": income_rows},
            {"statement": "balance_sheet", "currency": "USD", "unit": "thousands", "periods": [2025, 2024], "rows": balance_rows},
            {"statement": "cash_flow", "currency": "USD", "unit": "thousands", "periods": [2025, 2024], "rows": cash_rows},
        ]
    }
    input_path = single_statement_json(payload, "cli_tables.json")
    output_path = tmp_path / "report.md"
    completed = _run(
        "--input", str(input_path), "--format", "markdown", "--output", str(output_path),
        "--company", "CLI Demo Inc.", "--ticker", "DEMO", "--market", "US",
    )
    assert completed.returncode == 0, completed.stderr
    status = json.loads(completed.stdout)
    assert status == {"ok": True, "format": "markdown", "output": str(output_path)}
    report = output_path.read_text(encoding="utf-8")
    assert report.startswith("# CLI Demo Inc. - Financial Statement Analysis Report")
    for heading in ("## 1. Company Overview", "## 5. Solvency and Leverage Analysis", "## 10. Data Limitations and Sources"):
        assert heading in report
    assert "| Revenue | 1,000 | 800 |" in report
    assert "| Gross Margin | 40.00% | 37.50% |" in report
    # FY2024 ROE is skipped under the default average-balance convention (no FY2023 balance sheet).
    assert "| Return on Equity (ROE) | 28.00% | n/a |" in report
    assert "Validation results" in report
    assert "14 pass" in report or "pass" in report
    assert "CLI Demo Inc." in report
    detail = json.loads(output_path.with_suffix(".json").read_text(encoding="utf-8")) if output_path.with_suffix(".json").exists() else None
    assert detail is None  # only the requested output file is written


def test_cli_error_payload_for_missing_file(tmp_path):
    completed = _run("--input", str(tmp_path / "missing.pdf"))
    assert completed.returncode == 1
    payload = json.loads(completed.stdout)
    assert payload["ok"] is False
    assert payload["error"]["code"] == "file_not_found"
    assert payload["error"]["type"] == "DocumentParseError"


def test_cli_error_for_scanned_pdf(tmp_path):
    pypdf = pytest.importorskip("pypdf")
    writer = pypdf.PdfWriter()
    writer.add_blank_page(width=612, height=792)
    buffer = io.BytesIO()
    writer.write(buffer)
    scanned = tmp_path / "scan.pdf"
    scanned.write_bytes(buffer.getvalue())
    completed = _run("--input", str(scanned))
    assert completed.returncode == 1
    payload = json.loads(completed.stdout)
    assert payload["ok"] is False
    assert payload["error"]["code"] == "ocr_required"


def test_cli_invalid_argument_errors(tmp_path, csv_files):
    bad_currency = _run("--input", str(csv_files["cash_flow"]), "--currency", "EUR")
    assert bad_currency.returncode == 1
    assert json.loads(bad_currency.stdout)["error"]["code"] == "invalid_argument"

    bad_market = _run("--input", str(csv_files["cash_flow"]), "--market", "LSE")
    assert bad_market.returncode == 2  # argparse rejects invalid choices as a usage error


def test_cli_unsupported_format(tmp_path):
    path = tmp_path / "report.txt"
    path.write_text("plain text", encoding="utf-8")
    completed = _run("--input", str(path))
    assert completed.returncode == 1
    payload = json.loads(completed.stdout)
    assert payload["error"]["code"] == "unsupported_format"


def test_cli_balance_basis_ending_option(tmp_path):
    payload = {
        "company": {"name": "Ending Co.", "accounting_standard": "US GAAP", "reporting_currency": "USD"},
        "periods": [
            {"id": "FY2025", "fiscal_year": 2025, "period_type": "annual", "end_date": "2025-12-31"},
            {"id": "FY2024", "fiscal_year": 2024, "period_type": "annual", "end_date": "2024-12-31"},
        ],
        "statements": {
            "income_statement": {
                "periods": ["FY2025", "FY2024"], "unit_scale": 1, "currency": "USD",
                "fields": {
                    "revenue": {"values": {"FY2025": 1000, "FY2024": 800}},
                    "net_income": {"values": {"FY2025": 140, "FY2024": 80}},
                },
            },
            "balance_sheet": {
                "periods": ["FY2025", "FY2024"], "unit_scale": 1, "currency": "USD",
                "fields": {
                    "total_assets": {"values": {"FY2025": 1000, "FY2024": 860}},
                    "total_liabilities": {"values": {"FY2025": 470, "FY2024": 390}},
                    "total_equity": {"values": {"FY2025": 530, "FY2024": 470}},
                },
            },
        },
    }
    path = tmp_path / "ending.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    completed = _run("--input", str(path), "--balance-basis", "ending")
    assert completed.returncode == 0, completed.stderr
    result = json.loads(completed.stdout)
    fy2024 = result["ratios"]["FY2024"]["profitability"]
    assert fy2024["roe"]["status"] == "computed"
    assert fy2024["roe"]["value"] == pytest.approx(80.0 / 470.0)
    assert "explicit ending-balance convention" in fy2024["roe"]["convention"]
    assert any("Ending-balance ratio convention was explicitly requested" in item for item in result["limitations"])
