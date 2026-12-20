"""Integration tests with Financial Statement Analyzer and Financial Calculator."""
from __future__ import annotations

import json

import pytest

from sc_helpers import (
    base_payload,
    make_snapshot,
    price_rows,
    set_field,
    write_json_file,
)

from financial_calculator import CALCULATIONS, Calculator
from financial_statement_analyzer import FinancialStatementAnalyzer
from stock_comparison import StockComparator, get_capabilities
from stock_comparison.models import InputValidationError


def test_financial_statement_analyzer_integration_from_normalized_payload(comparator, payload_aaa, payload_bbb, snapshot_aaa):
    result = comparator.compare(
        ["AAA", "BBB"],
        financial_data={"AAA": payload_aaa, "BBB": payload_bbb},
        market_data={"snapshots": {"AAA": snapshot_aaa, "BBB": make_snapshot(ticker="BBB", price=20.0)}},
        mode="fundamentals",
    )
    assert result["financial_metrics"]["AAA"]["accounting_standard"] == "US GAAP"
    assert result["financial_metrics"]["AAA"]["reporting_currency"] == "USD"
    assert result["financial_metrics"]["AAA"]["period"] == "FY2025"
    metrics = result["financial_metrics"]["AAA"]["metrics"]
    assert metrics["gross_margin"]["value"] == pytest.approx(0.40)
    assert metrics["operating_margin"]["value"] == pytest.approx(0.20)
    assert metrics["net_margin"]["value"] == pytest.approx(0.14)
    assert metrics["current_ratio"]["value"] == pytest.approx(550.0 / 170.0)
    assert metrics["free_cash_flow"]["value"] == pytest.approx(130.0)
    assert metrics["revenue_growth"]["value"] == pytest.approx(0.25)
    assert result["data_sources"]["financial_statements"]["AAA"]["type"] == "normalized_payload"
    # Snapshot source provenance is preserved.
    assert result["data_sources"]["market_snapshots"]["AAA"]["source"] == "synthetic test snapshot"


def test_financial_statement_analyzer_result_is_accepted_unchanged(tmp_path, comparator):
    analyzer = FinancialStatementAnalyzer()
    payload = base_payload(company_name="Alpha Test Inc.")
    path = write_json_file(tmp_path, "alpha.json", payload)
    fsa_result = analyzer.analyze(path)
    result = comparator.compare(
        ["AAA", "BBB"],
        financial_data={"AAA": fsa_result, "BBB": base_payload(company_name="Beta Test Inc.", revenue=1500.0)},
        mode="fundamentals",
    )
    assert result["financial_metrics"]["AAA"]["metrics"]["gross_margin"]["value"] == pytest.approx(0.40)
    assert result["data_sources"]["financial_statements"]["AAA"]["type"] == "fsa_result"
    # Ratio entries preserve FSA inputs and formulas.
    gross = result["financial_metrics"]["AAA"]["metrics"]["gross_margin"]
    assert gross["formula"]
    assert gross["inputs"] == {"revenue": 1000.0, "cost_of_goods_sold": 600.0}
    assert gross["periods_used"] == ["FY2025"]


def test_financial_statement_file_path_input(tmp_path, comparator):
    path_a = write_json_file(tmp_path, "aaa.json", base_payload(company_name="Alpha Test Inc."))
    path_b = write_json_file(tmp_path, "bbb.json", base_payload(company_name="Beta Test Inc.", revenue=1500.0))
    result = comparator.compare(["AAA", "BBB"], financial_data={"AAA": path_a, "BBB": path_b}, mode="fundamentals")
    assert result["data_sources"]["financial_statements"]["AAA"]["type"] == "file"
    assert result["data_sources"]["financial_statements"]["AAA"]["file_name"] == "aaa.json"
    assert result["data_sources"]["financial_statements"]["AAA"]["sha256"]
    assert result["financial_metrics"]["BBB"]["metrics"]["revenue"]["value"] == pytest.approx(1500.0)


def test_ticker_mismatch_between_request_and_financial_data_rejected(tmp_path, comparator):
    analyzer = FinancialStatementAnalyzer()
    path = write_json_file(tmp_path, "beta.json", base_payload(company_name="Beta Test Inc."))
    fsa_result = analyzer.analyze(path, ticker="BBB")
    with pytest.raises(InputValidationError) as excinfo:
        comparator.compare(
            ["AAA", "BBB"],
            financial_data={"AAA": fsa_result, "BBB": base_payload(company_name="Beta Test Inc.")},
            mode="fundamentals",
        )
    assert excinfo.value.code == "ticker_mismatch"


def _incomplete_debt_workbook(tmp_path):
    import sc_helpers

    path = tmp_path / "incomplete_debt.xlsx"
    sc_helpers.write_xlsx(path, {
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


def test_upstream_warnings_and_incomplete_debt_are_preserved(tmp_path, comparator):
    workbook = _incomplete_debt_workbook(tmp_path)
    result = comparator.compare(
        ["AAA", "BBB"],
        financial_data={"AAA": workbook, "BBB": base_payload(company_name="Beta Test Inc.", revenue=1500.0)},
        market_data={"snapshots": {"AAA": make_snapshot(price=42.0), "BBB": make_snapshot(ticker="BBB", price=20.0)}},
        mode="fundamentals",
    )
    assert any("total_debt" in warning and warning.startswith("[AAA]") for warning in result["warnings"])
    assert any("Financial Statement Analyzer" in item for item in result["limitations"])
    assert result["data_sources"]["financial_statements"]["AAA"]["type"] == "file"
    # The derived debt from only long_term_debt is marked incomplete and EV is not computed.
    valuation = result["valuation_metrics"]["AAA"]
    assert valuation["metrics"]["enterprise_value"]["status"] == "incomplete"
    assert "incomplete" in valuation["metrics"]["enterprise_value"]["reason"].lower()
    assert "short_term_debt" in valuation["metrics"]["enterprise_value"]["reason"]


def test_upstream_validation_failures_are_surfaced_as_issues(comparator):
    payload_aaa = base_payload(company_name="Alpha Test Inc.")
    set_field(payload_aaa, "income_statement", "gross_profit", current=123.0, prior=123.0)
    result = comparator.compare(
        ["AAA", "BBB"],
        financial_data={"AAA": payload_aaa, "BBB": base_payload(company_name="Beta Test Inc.", revenue=1500.0)},
        mode="fundamentals",
    )
    failures = [item for item in result["validation"]["issues"] if item["code"] == "financial_validation_fail"]
    assert failures
    assert result["validation"]["summary"]["error"] >= 1
    assert any("validation reported" in warning for warning in result["warnings"])


def test_calculator_adapter_uses_registered_calculations(comparator, payload_aaa, payload_bbb, snapshot_aaa):
    result = comparator.compare(
        ["AAA", "BBB"],
        financial_data={"AAA": payload_aaa, "BBB": payload_bbb},
        market_data={
            "snapshots": {"AAA": snapshot_aaa, "BBB": make_snapshot(ticker="BBB", price=20.0)},
            "prices": {"AAA": price_rows("AAA"), "BBB": price_rows("BBB", closes=[10.0, 10.5, 10.2, 10.8, 10.6, 11.0, 11.2])},
            "risk_free_rate": 0.04,
        },
    )
    metrics = result["financial_metrics"]["AAA"]["metrics"]
    envelope = Calculator.calculate("gross_margin", {"revenue": 1000.0, "cost_of_goods_sold": 600.0})
    assert metrics["gross_margin"]["calculator"] == "gross_margin"
    assert metrics["gross_margin"]["method"] == "calculator"
    assert metrics["gross_margin"]["value"] == pytest.approx(envelope["result"]["value"])

    pe = result["valuation_metrics"]["AAA"]["metrics"]["pe_ratio"]
    assert pe["calculator"] == "pe_ratio"
    assert pe["value"] == pytest.approx(42.0 / 1.4)

    sharpe = result["risk_metrics"]["AAA"]["sharpe_ratio"]
    assert sharpe["calculator"] == "sharpe_ratio"
    assert sharpe["method"] == "calculator"

    beta = result["risk_metrics"]["AAA"]["beta"]
    assert beta["status"] == "skipped"
    assert beta["reason"].startswith("No benchmark price history was supplied")

    capabilities = get_capabilities()
    for name in capabilities["integrations"]["financial_calculator"]:
        assert name in CALCULATIONS


def test_explicit_ending_balance_basis_is_passed_to_analyzer(payload_aaa, payload_bbb):
    comparator = StockComparator(balance_basis="ending")
    result = comparator.compare(
        ["AAA", "BBB"],
        financial_data={"AAA": payload_aaa, "BBB": payload_bbb},
        mode="fundamentals",
    )
    assert result["options"]["balance_basis"] == "ending"
    roa = result["financial_metrics"]["AAA"]["metrics"]["roa"]
    assert roa["value"] == pytest.approx(140.0 / 1000.0)
    assert "ending" in (roa.get("convention") or "").lower()


def test_completed_result_is_not_mutated_by_comparator(tmp_path, comparator):
    analyzer = FinancialStatementAnalyzer()
    path = write_json_file(tmp_path, "alpha.json", base_payload())
    fsa_result = analyzer.analyze(path)
    before = json.dumps(fsa_result, sort_keys=True)
    comparator.compare(
        ["AAA", "BBB"],
        financial_data={"AAA": fsa_result, "BBB": base_payload(revenue=1500.0)},
        mode="fundamentals",
    )
    assert json.dumps(fsa_result, sort_keys=True) == before
