"""Tests for the five supported research task types and Skill integration."""
from __future__ import annotations

import copy
import json
import pathlib

import pytest

from fra_helpers import (
    EXAMPLES,
    base_payload,
    benchmark_rows,
    company_analysis_plan,
    comparison_plan,
    comprehensive_plan,
    full_market_data,
    historical_plan,
    make_snapshot,
    price_rows,
    two_payloads,
)

from financial_calculator import Calculator
from financial_research_assistant import FinancialResearchAssistant
from financial_statement_analyzer import FinancialStatementAnalyzer
from stock_comparison import StockComparator

_WACC_INPUTS = {
    "equity_value": 500.0,
    "debt_value": 300.0,
    "cost_of_equity": 0.10,
    "cost_of_debt": 0.06,
    "tax_rate": 0.25,
}


def test_financial_calculation_uses_financial_calculator(assistant):
    plan = {
        "request_id": "calc-001",
        "task_type": "financial_calculation",
        "calculation": "wacc",
        "inputs": _WACC_INPUTS,
        "output": {"format": "json", "language": "en"},
    }
    validation = assistant.validate_plan(plan)
    assert validation["valid"] is True
    assert validation["errors"] == []
    assert validation["missing_inputs"] == []
    assert [step["capability"] for step in validation["steps"]] == ["calculate_financial_metric"]

    result = assistant.execute(plan)
    assert result["status"] == "completed"
    assert result["completed_modules"] == ["financial_calculation"]
    assert result["skipped_modules"] == [] and result["failed_modules"] == []
    assert result["errors"] == []
    assert result["companies"] == []
    assert result["verification"]["valid"] is True

    direct = Calculator.calculate("wacc", _WACC_INPUTS)
    envelope = result["results"]["financial_calculation"]
    assert envelope["calculation"] == "wacc"
    assert envelope["result"]["wacc"] == pytest.approx(direct["result"]["wacc"])
    assert envelope["result"] == direct["result"]
    assert envelope["formula"] == direct["formula"]
    assert envelope["units"] == direct["units"]
    assert envelope["assumptions"] == direct["assumptions"]

    evidence = result["evidence"]
    assert [e["metric"] for e in evidence] == ["wacc", "equity_weight", "debt_weight", "after_tax_cost_of_debt"]
    assert all(e["type"] == "calculated_metric" and e["status"] == "computed" for e in evidence)
    wacc_evidence = evidence[0]
    assert wacc_evidence["value"] == pytest.approx(direct["result"]["wacc"])
    assert wacc_evidence["formula"] == direct["formula"]
    assert wacc_evidence["inputs"]["equity_value"] == 500.0
    assert wacc_evidence["assumptions"] == direct["assumptions"]
    assert wacc_evidence["source"]["type"] == "calculation_inputs"

    findings = result["findings"]
    assert len(findings) == 1
    finding = findings[0]
    assert finding["type"] == "calculation" and finding["status"] == "supported"
    assert finding["evidence_ids"] == [wacc_evidence["evidence_id"]]
    assert finding["references"][0]["value"] == pytest.approx(direct["result"]["wacc"])
    assert "wacc = 0.079375 (7.94%)" in finding["statement"]
    assert json.loads(assistant.generate_report(result, format="json"))["status"] == "completed"


def test_financial_calculation_explicit_percent_rate_unit(assistant):
    plan = {
        "task_type": "financial_calculation",
        "calculation": "npv",
        "inputs": {"cash_flows": [-100.0, 60.0, 60.0], "rate": 10.0},
        "rate_unit": "percent",
    }
    result = assistant.execute(plan)
    assert result["status"] == "completed"
    direct = Calculator.calculate("npv", {"cash_flows": [-100.0, 60.0, 60.0], "rate": 10.0}, rate_unit="percent")
    assert result["results"]["financial_calculation"]["result"]["npv"] == pytest.approx(direct["result"]["npv"])
    assert result["results"]["financial_calculation"]["inputs"]["rate_unit_applied"] == "percent"
    assert result["evidence"][0]["value"] == pytest.approx(direct["result"]["npv"])
    assert result["verification"]["valid"] is True


def test_company_analysis_uses_financial_statement_analyzer(assistant, tmp_path):
    payload = base_payload(company_name="Alpha Test Inc.")
    report_path = tmp_path / "alpha.json"
    report_path.write_text(json.dumps(payload), encoding="utf-8")
    plan = company_analysis_plan(None, companies=[
        {"ticker": "AAA", "name": "Alpha Test Inc.", "market": "US", "financial_report": "alpha.json"}
    ])
    result = assistant.execute(plan, base_dir=tmp_path)
    assert result["status"] == "completed"
    assert result["completed_modules"] == ["financial_analysis"]
    assert result["verification"]["valid"] is True
    assert result["errors"] == []

    analysis = result["results"]["financial_analysis"]["companies"]["AAA"]
    direct = FinancialStatementAnalyzer().analyze(report_path, ticker="AAA")
    assert result["results"]["financial_analysis"]["selected_period"] == "FY2025"
    assert analysis["company"]["name"] == direct["company"]["name"]
    assert analysis["company"]["accounting_standard"] == direct["company"]["accounting_standard"] == "US GAAP"
    assert analysis["ratios"]["FY2025"]["profitability"]["roe"]["value"] == pytest.approx(
        direct["ratios"]["FY2025"]["profitability"]["roe"]["value"]
    )
    assert analysis["statements"]["income_statement"]["fields"]["revenue"]["values"]["FY2025"] == (
        direct["statements"]["income_statement"]["fields"]["revenue"]["values"]["FY2025"]
    )

    evidence = {e["metric"]: e for e in result["evidence"] if e["company"] == "AAA"}
    assert evidence["roe"]["type"] == "financial_metric"
    assert evidence["roe"]["period"] == "FY2025"
    assert evidence["roe"]["value"] == pytest.approx(direct["ratios"]["FY2025"]["profitability"]["roe"]["value"])
    assert evidence["gross_margin"]["value"] == pytest.approx(
        direct["ratios"]["FY2025"]["profitability"]["gross_margin"]["value"]
    )
    assert evidence["current_ratio"]["value"] == pytest.approx(
        direct["ratios"]["FY2025"]["liquidity"]["current_ratio"]["value"]
    )
    assert evidence["debt_to_equity"]["value"] == pytest.approx(
        direct["ratios"]["FY2025"]["solvency"]["debt_to_equity"]["value"]
    )
    assert evidence["revenue"]["value"] == pytest.approx(
        direct["statements"]["income_statement"]["fields"]["revenue"]["values"]["FY2025"]
    )
    assert evidence["revenue_growth"]["value"] == pytest.approx(0.25)
    assert evidence["operating_cash_flow"]["currency"] == "USD"
    assert evidence["revenue"]["source"]["input_type"] == "file"
    assert evidence["revenue"]["source"]["document"] == "alpha.json"
    assert evidence["roe"]["source"]["document"] == "alpha.json"

    supported = [f for f in result["findings"] if f["status"] == "supported"]
    assert supported and all(f["type"] == "metric" for f in supported)
    assert any("Return on equity (ROE)" in f["statement"] and "29.35%" in f["statement"] for f in supported)
    assert all(f["references"] for f in supported)

    # Upstream limitations and missing_data from the analyzer are preserved.
    assert any(f"[AAA] {limitation}" in result["limitations"] for limitation in direct["limitations"])
    assert result["missing_data"] == [
        {**item, "ticker": "AAA", "upstream": "financial_statement_analyzer"}
        for item in direct["missing_data"]
    ]
    assert result["warnings"] == []
    assert result["data_sources"]["financial_statements"]["AAA"]["file_name"] == "alpha.json"


def test_company_analysis_normalized_payload_and_category_selection(assistant):
    payload = base_payload()
    plan = {
        "task_type": "company_analysis",
        "companies": [{"ticker": "AAA", "financial_report": payload}],
        "analysis": {"profitability": True},
    }
    validation = assistant.validate_plan(plan)
    assert validation["valid"] is True
    result = assistant.execute(plan)
    assert result["status"] == "completed"
    assert result["verification"]["valid"] is True
    categories = result["results"]["financial_analysis"]["categories"]
    assert categories == ["profitability"]
    metrics = {e["metric"] for e in result["evidence"]}
    assert "revenue" in metrics and "roe" in metrics and "revenue_growth" in metrics
    assert "current_ratio" not in metrics and "debt_to_equity" not in metrics
    assert "operating_cash_flow" not in metrics and "asset_turnover" not in metrics
    # Normalized payload evidence must not leak temporary file names.
    for record in result["evidence"]:
        assert record["source"]["input_type"] == "normalized_payload"
        assert record["source"]["document"] is None
        assert all(item.get("document") is None for item in record["sources"])


def test_company_analysis_completed_result_and_period_selection(assistant, tmp_path):
    payload = base_payload()
    payload_path = tmp_path / "alpha.json"
    payload_path.write_text(json.dumps(payload), encoding="utf-8")
    direct = FinancialStatementAnalyzer().analyze(payload_path, ticker="AAA")
    plan = {
        "task_type": "company_analysis",
        "companies": [{"ticker": "AAA", "financial_report": direct}],
        "period": "FY2024",
        "analysis": {"profitability": True, "leverage": True},
    }
    result = assistant.execute(plan)
    assert result["status"] == "completed"
    assert result["verification"]["valid"] is True
    assert result["results"]["financial_analysis"]["selected_period"] == "FY2024"
    assert result["results"]["financial_analysis"]["companies"]["AAA"] == direct
    evidence = {e["metric"]: e for e in result["evidence"]}
    assert evidence["revenue"]["period"] == "FY2024"
    assert evidence["revenue"]["value"] == pytest.approx(800.0)
    assert evidence["revenue"]["source"]["input_type"] == "fsa_result"
    assert all(e["period"] == "FY2024" for e in result["evidence"])

    invalid_period_plan = copy.deepcopy(plan)
    invalid_period_plan.pop("companies")
    invalid_period_plan["companies"] = [{"ticker": "AAA", "financial_report": direct}]
    invalid_period_plan["period"] = "FY1999"
    failed = assistant.execute(invalid_period_plan)
    assert failed["status"] == "failed"
    assert failed["failed_modules"] == ["financial_analysis"]
    assert failed["errors"][0]["code"] == "period_not_found"
    assert failed["verification"]["valid"] is True


def test_company_comparison_uses_stock_comparison(assistant, payloads):
    p1, p2 = payloads
    market = {
        "snapshots": {
            "AAA": make_snapshot(),
            "BBB": make_snapshot(ticker="BBB", company_name="Beta Test Inc.", price=20.0),
        }
    }
    plan = comparison_plan(payloads=(p1, p2), market=market)
    validation = assistant.validate_plan(plan)
    assert validation["valid"] is True
    assert [step["capability"] for step in validation["steps"]] == ["compare_companies"]
    assert validation["analysis"]["historical_performance"] is False
    assert validation["analysis"]["risk"] is False

    result = assistant.execute(plan)
    assert result["status"] == "completed"
    assert result["completed_modules"] == ["financial_analysis", "valuation_analysis"]
    assert result["skipped_modules"] == [] and result["failed_modules"] == []
    assert result["verification"]["valid"] is True
    assert result["errors"] == []
    assert result["results"]["historical_performance"] is None
    assert result["results"]["risk_analysis"] is None

    direct = StockComparator().compare(
        ["AAA", "BBB"],
        financial_data={"AAA": p1, "BBB": p2},
        market_data={"snapshots": market["snapshots"]},
        mode="fundamentals",
    )
    evidence = {(e["company"], e["metric"]): e for e in result["evidence"]}
    for ticker in ("AAA", "BBB"):
        for metric in ("revenue", "roe", "gross_margin", "current_ratio", "debt_to_equity", "free_cash_flow"):
            expected = direct["financial_metrics"][ticker]["metrics"][metric]["value"]
            assert evidence[(ticker, metric)]["value"] == pytest.approx(expected)
            assert evidence[(ticker, metric)]["period"] == "FY2025"
        for metric in ("market_cap", "eps", "pe_ratio", "earnings_yield", "pb_ratio", "ps_ratio", "enterprise_value"):
            expected = direct["valuation_metrics"][ticker]["metrics"][metric]["value"]
            assert evidence[(ticker, metric)]["value"] == pytest.approx(expected)
        assert evidence[(ticker, "forward_pe")]["status"] == "skipped"
        assert evidence[(ticker, "pe_ratio")]["currency"] is None
        assert evidence[(ticker, "market_cap")]["currency"] == "USD"

    # Upstream warnings are preserved with their upstream prefix.
    for warning in direct["warnings"]:
        assert f"[stock_comparison] {warning}" in result["warnings"]
    for limitation in direct["limitations"]:
        assert f"[stock_comparison] {limitation}" in result["limitations"]

    # Comparison values and finding statements are generated from Stock Comparison rows.
    comparisons = result["results"]["financial_analysis"]["comparisons"]
    assert comparisons["profitability"]["roe"]["status"] == "computed"
    assert result["results"]["valuation_analysis"]["comparisons"]["pe_ratio"]["status"] == "computed"
    roe_finding = next(
        f for f in result["findings"] if f["type"] == "comparison" and f["metric"] == "roe"
    )
    assert roe_finding["status"] == "supported"
    assert set(roe_finding["companies"]) == {"AAA", "BBB"}
    assert len(roe_finding["evidence_ids"]) == 2
    roe_aaa = direct["financial_metrics"]["AAA"]["metrics"]["roe"]["value"] * 100
    roe_bbb = direct["financial_metrics"]["BBB"]["metrics"]["roe"]["value"] * 100
    assert f"{roe_aaa:.2f}%" in roe_finding["statement"] and f"{roe_bbb:.2f}%" in roe_finding["statement"]
    pe_finding = next(
        f for f in result["findings"] if f["type"] == "comparison" and f["metric"] == "pe_ratio"
    )
    pe_aaa = direct["valuation_metrics"]["AAA"]["metrics"]["pe_ratio"]["value"]
    pe_bbb = direct["valuation_metrics"]["BBB"]["metrics"]["pe_ratio"]["value"]
    assert f"{pe_aaa:.2f}x" in pe_finding["statement"] and f"{pe_bbb:.2f}x" in pe_finding["statement"]


def test_historical_performance_requires_only_prices(assistant):
    plan = historical_plan()
    validation = assistant.validate_plan(plan)
    assert validation["valid"] is True
    assert validation["missing_inputs"] == []
    assert [step["capability"] for step in validation["steps"]] == ["analyze_historical_performance"]

    result = assistant.execute(plan)
    assert result["status"] == "completed"
    assert result["completed_modules"] == ["historical_performance", "risk_analysis"]
    assert result["results"]["financial_analysis"] is None
    assert result["results"]["valuation_analysis"] is None
    assert result["verification"]["valid"] is True
    financial_sources = result["data_sources"].get("financial_statements") or {}
    assert all(state.get("status") == "not_requested" for state in financial_sources.values())
    assert set(result["data_sources"]["price_history"]) == {"AAA", "BBB"}

    direct = StockComparator().compare(
        ["AAA", "BBB"],
        market_data={
            "prices": plan["market_data"]["prices"],
            "benchmarks": plan["market_data"]["benchmarks"],
            "risk_free_rate": 0.04,
        },
        mode="historical_performance",
    )
    evidence = {(e["company"], e["metric"]): e for e in result["evidence"]}
    for ticker in ("AAA", "BBB"):
        for metric in ("cumulative_return", "annualized_return"):
            assert evidence[(ticker, metric)]["value"] == pytest.approx(
                direct["historical_performance_metrics"][ticker]["metrics"][metric]["value"]
            )
            assert evidence[(ticker, metric)]["type"] == "historical_performance_metric"
            assert evidence[(ticker, metric)]["period"] is None
        for metric in ("annualized_volatility", "max_drawdown", "sharpe_ratio"):
            assert evidence[(ticker, metric)]["value"] == pytest.approx(
                direct["risk_metrics"][ticker][metric]["value"]
            )
            assert evidence[(ticker, metric)]["type"] == "risk_metric"
    assert evidence[("AAA", "beta")]["value"] == pytest.approx(direct["risk_metrics"]["AAA"]["beta"]["value"])
    assert evidence[("BBB", "beta")]["status"] == "skipped"
    assert evidence[("AAA", "cumulative_return")]["source"]["type"] == "price_history"
    assert evidence[("AAA", "cumulative_return")]["inputs"]["first_price"] == pytest.approx(30.0)
    assert evidence[("AAA", "cumulative_return")]["inputs"]["last_price"] == pytest.approx(33.0)

    correlation = next(
        e for e in result["evidence"] if e["metric"] == "correlation" and e["type"] == "risk_metric"
    )
    assert correlation["pair"] == ["AAA", "BBB"]
    assert correlation["value"] == pytest.approx(direct["risk_comparisons"]["correlations"][0]["value"])
    pairwise = next(f for f in result["findings"] if f["type"] == "pairwise")
    assert pairwise["status"] == "supported"
    assert pairwise["evidence_ids"] == [correlation["evidence_id"]]
    assert any(f["type"] == "limitation" and f["metric"] == "beta" for f in result["findings"])


def test_comprehensive_research_combines_modules(assistant, payloads):
    p1, p2 = payloads
    plan = comprehensive_plan(payloads=(p1, p2))
    validation = assistant.validate_plan(plan)
    assert validation["valid"] is True
    assert validation["missing_inputs"] == []
    assert [step["capability"] for step in validation["steps"]] == [
        "compare_companies", "analyze_historical_performance",
    ]
    result = assistant.execute(plan)
    assert result["status"] == "completed"
    assert result["completed_modules"] == [
        "financial_analysis", "valuation_analysis", "historical_performance", "risk_analysis",
    ]
    assert result["skipped_modules"] == [] and result["failed_modules"] == []
    assert result["verification"]["valid"] is True
    assert result["errors"] == []
    assert all(result["results"][slot] is not None for slot in (
        "financial_analysis", "valuation_analysis", "historical_performance", "risk_analysis",
    ))
    assert result["results"]["financial_calculation"] is None

    # Evidence values match direct public Skill calls.
    direct_fund = StockComparator().compare(
        ["AAA", "BBB"],
        financial_data={"AAA": p1, "BBB": p2},
        market_data={"snapshots": plan["market_data"]["snapshots"]},
        mode="fundamentals",
    )
    direct_perf = StockComparator().compare(
        ["AAA", "BBB"],
        market_data={
            "prices": plan["market_data"]["prices"],
            "benchmarks": plan["market_data"]["benchmarks"],
            "risk_free_rate": 0.04,
        },
        mode="historical_performance",
    )
    evidence = {(e["company"], e["metric"]): e for e in result["evidence"] if e.get("company")}
    assert evidence[("AAA", "roe")]["value"] == pytest.approx(
        direct_fund["financial_metrics"]["AAA"]["metrics"]["roe"]["value"]
    )
    assert evidence[("BBB", "pe_ratio")]["value"] == pytest.approx(
        direct_fund["valuation_metrics"]["BBB"]["metrics"]["pe_ratio"]["value"]
    )
    assert evidence[("AAA", "max_drawdown")]["value"] == pytest.approx(
        direct_perf["risk_metrics"]["AAA"]["max_drawdown"]["value"]
    )

    # Evidence and findings cover all evidence types and multiple finding types.
    types = {e["type"] for e in result["evidence"]}
    assert {"financial_metric", "valuation_metric", "historical_performance_metric", "risk_metric"} <= types
    finding_types = {f["type"] for f in result["findings"]}
    assert {"comparison", "pairwise", "limitation"} <= finding_types
    assert {f["status"] for f in result["findings"]} <= {"supported", "limited", "hypothesis"}
    # Every finding references existing evidence; supported ones only computed evidence.
    ev_map = {e["evidence_id"]: e for e in result["evidence"]}
    for finding in result["findings"]:
        assert finding["evidence_ids"]
        for eid in finding["evidence_ids"]:
            assert eid in ev_map
            if finding["status"] == "supported":
                assert ev_map[eid]["status"] == "computed"

    # Combined sources, company metadata, warnings and limitations.
    assert set(result["data_sources"]["financial_statements"]) == {"AAA", "BBB"}
    assert set(result["data_sources"]["price_history"]) == {"AAA", "BBB"}
    assert len(result["companies"]) == 2
    second = next(c for c in result["companies"] if c["ticker"] == "BBB")
    assert second["name"] == "Beta Test Inc."
    assert second["accounting_standard"] == "US GAAP"
    assert second["reporting_currency"] == "USD"
    assert second["data_available"]["financial_statements"] is True
    assert second["data_available"]["market_snapshot"] is True
    assert second["data_available"]["price_history"] is True
    assert any("US market inferred" in warning for warning in result["warnings"])
    assert len(result["limitations"]) > 5
    assert result["licensing"]["metadata"]
    assert all(
        record.get("license_name") is None and record.get("redistribution_allowed") is None
        for record in result["licensing"]["metadata"]
    )

    markdown = assistant.generate_report(result, format="markdown")
    headings = [line for line in markdown.splitlines() if line.startswith("## ")]
    assert "## 1. Executive Summary" in headings
    assert "## 10. Comparative Analysis" in headings
    assert headings[-1] == f"## {len(headings)}. Sources and Methodology"
    roe = evidence[("AAA", "roe")]
    assert f"{roe['value'] * 100:.2f}%" in markdown
    volatility = evidence[("AAA", "annualized_volatility")]
    assert f"{volatility['value'] * 100:.2f}%" in markdown
    assert "no investment recommendation" in markdown.lower()
