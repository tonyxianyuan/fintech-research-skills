"""Validation, security, missing-input and partial-execution tests."""
from __future__ import annotations

import copy
import json

import pytest

from fra_helpers import (
    base_payload,
    company_analysis_plan,
    comparison_plan,
    error_codes,
    full_market_data,
    historical_plan,
    make_snapshot,
    price_rows,
    two_payloads,
)

from financial_research_assistant import FinancialResearchAssistant


def test_invalid_task_and_plan_shapes(assistant):
    result = assistant.execute({"task_type": "hack", "companies": ["AAA", "BBB"]})
    assert result["status"] == "failed"
    assert "unsupported_task_type" in error_codes(result)
    assert result["completed_modules"] == [] and result["results"]["financial_analysis"] is None
    assert result["verification"]["valid"] is True

    for bad_plan in ([], "plan", None, 123):
        failed = assistant.execute(bad_plan)
        assert failed["status"] == "failed"
        assert "invalid_plan" in error_codes(failed)

    unknown_field = assistant.execute({
        "task_type": "company_analysis",
        "companies": ["AAA"],
        "capability": "os.system",
    })
    assert unknown_field["status"] == "failed"
    assert "unsupported_plan_field" in error_codes(unknown_field)

    task_field = assistant.execute({
        "task_type": "financial_calculation",
        "calculation": "npv",
        "inputs": {"cash_flows": [-100, 60, 60], "rate": 0.1},
        "companies": ["AAA"],
    })
    assert task_field["status"] == "failed"
    assert "unsupported_plan_field" in error_codes(task_field)

    analysis_with_market = assistant.execute({
        "task_type": "company_analysis",
        "companies": [{"ticker": "AAA", "financial_report": base_payload()}],
        "market_data": {"prices": {"AAA": price_rows("AAA")}},
    })
    assert analysis_with_market["status"] == "failed"
    assert "unsupported_plan_field" in error_codes(analysis_with_market)


def test_non_json_values_and_non_finite_numbers_rejected(assistant):
    nan_plan = {
        "task_type": "financial_calculation",
        "calculation": "npv",
        "inputs": {"cash_flows": [-100, 60, 60], "rate": float("nan")},
    }
    result = assistant.execute(nan_plan)
    assert result["status"] == "failed"
    assert "non_json_plan_value" in error_codes(result)

    object_plan = {
        "task_type": "company_analysis",
        "companies": [{"ticker": "AAA", "financial_report": object()}],
    }
    failed = assistant.execute(object_plan)
    assert failed["status"] == "failed"
    assert "non_json_plan_value" in error_codes(failed)

    # A plan cannot specify a Python callable as a handler or capability.
    callable_plan = {
        "task_type": "financial_calculation",
        "calculation": "wacc",
        "inputs": {
            "equity_value": 500, "debt_value": 300,
            "cost_of_equity": 0.1, "cost_of_debt": 0.06, "tax_rate": 0.25,
        },
        "handler": lambda: None,
    }
    callable_result = assistant.execute(callable_plan)
    assert callable_result["status"] == "failed"
    assert {"non_json_plan_value", "unsupported_plan_field"} & error_codes(callable_result)


def test_analysis_selection_validation(assistant):
    plan = company_analysis_plan()
    plan["analysis"] = {"valuation": True}
    result = assistant.execute(plan)
    assert result["status"] == "failed"
    assert "unsupported_analysis_module" in error_codes(result)

    plan = company_analysis_plan()
    plan["analysis"] = {"profitability": "yes"}
    result = assistant.execute(plan)
    assert result["status"] == "failed"
    assert "invalid_analysis_value" in error_codes(result)

    plan = company_analysis_plan()
    plan["analysis"] = {"profitability": False}
    result = assistant.execute(plan)
    assert result["status"] == "failed"
    assert "empty_analysis_selection" in error_codes(result)

    hist = historical_plan()
    hist["analysis"] = {"valuation": True}
    result = assistant.execute(hist)
    assert result["status"] == "failed"
    assert "unsupported_analysis_module" in error_codes(result)

    unknown_key = company_analysis_plan()
    unknown_key["analysis"] = {"profitability": True, "magic": True}
    result = assistant.execute(unknown_key)
    assert result["status"] == "failed"
    assert "unsupported_analysis_module" in error_codes(result)


def test_missing_required_inputs_yield_needs_input(assistant):
    # company_analysis without a report
    result = assistant.execute({"task_type": "company_analysis", "companies": ["AAA"]})
    assert result["status"] == "needs_input"
    assert "companies[0].financial_report" in result["missing_inputs"]
    assert result["skipped_modules"] == ["financial_analysis"]
    assert any(item["code"] == "missing_input" for item in result["validation"]["input_issues"])
    assert result["verification"]["valid"] is True

    # financial_calculation missing calculation or parameters
    result = assistant.execute({"task_type": "financial_calculation", "inputs": {}})
    assert result["status"] == "needs_input"
    assert "calculation" in result["missing_inputs"]

    result = assistant.execute({"task_type": "financial_calculation", "calculation": "wacc"})
    assert result["status"] == "needs_input"
    assert "inputs" in result["missing_inputs"]

    result = assistant.execute({
        "task_type": "financial_calculation",
        "calculation": "wacc",
        "inputs": {"equity_value": 500.0},
    })
    assert result["status"] == "needs_input"
    assert set(result["missing_inputs"]) == {
        "inputs.debt_value", "inputs.cost_of_equity", "inputs.cost_of_debt", "inputs.tax_rate",
    }
    assert result["skipped_modules"] == ["financial_calculation"]

    # historical_performance without prices
    result = assistant.execute({"task_type": "historical_performance", "companies": ["AAA", "BBB"]})
    assert result["status"] == "needs_input"
    assert "market_data.prices" in result["missing_inputs"]
    assert result["skipped_modules"] == ["historical_performance", "risk_analysis"]

    # comparison with no data at all
    result = assistant.execute({"task_type": "company_comparison", "companies": ["AAA", "BBB"]})
    assert result["status"] == "needs_input"
    assert "companies[0].financial_report" in result["missing_inputs"]
    assert "companies[1].financial_report" in result["missing_inputs"]
    assert "market_data.prices" in result["missing_inputs"]
    assert result["steps"] if "steps" in result else True  # result has no steps key; execution steps empty
    assert result["execution"]["steps"] == []


def test_company_comparison_defaults_do_not_require_market_data(assistant, payloads):
    plan = comparison_plan(payloads=payloads, market=None)
    validation = assistant.validate_plan(plan)
    assert validation["valid"] is True
    assert validation["missing_inputs"] == []
    assert validation["analysis"]["profitability"] is True
    assert validation["analysis"]["valuation"] is False
    assert validation["analysis"]["historical_performance"] is False
    result = assistant.execute(plan)
    assert result["status"] == "completed"
    assert result["completed_modules"] == ["financial_analysis"]
    assert result["skipped_modules"] == []
    assert [step["capability"] for step in result["execution"]["steps"]] == ["compare_companies"]


def test_explicit_valuation_without_snapshots_is_partial(assistant, payloads):
    plan = comparison_plan(payloads=payloads, market=None, analysis={"profitability": True, "valuation": True})
    validation = assistant.validate_plan(plan)
    assert validation["valid"] is True
    assert "market_data.snapshots" in validation["missing_inputs"]
    result = assistant.execute(plan)
    assert result["status"] == "partial"
    assert result["completed_modules"] == ["financial_analysis"]
    assert result["skipped_modules"] == ["valuation_analysis"]
    assert "market_data.snapshots" in result["missing_inputs"]
    assert result["errors"] == []
    assert result["verification"]["valid"] is True
    assert result["results"]["valuation_analysis"] is None
    assert any(f["metric"] == "roe" and f["status"] == "supported" for f in result["findings"])


def test_partial_execution_preserves_completed_results(assistant):
    p1 = base_payload(company_name="Alpha Test Inc.")
    plan = {
        "task_type": "company_comparison",
        "companies": [
            {"ticker": "AAA", "financial_report": p1},
            {"ticker": "BBB"},
        ],
        "market_data": {"prices": {"AAA": price_rows("AAA"), "BBB": price_rows("BBB")}},
        "analysis": {"profitability": True, "historical_performance": True},
    }
    validation = assistant.validate_plan(plan)
    assert validation["valid"] is True
    assert validation["missing_inputs"] == ["companies[1].financial_report"]
    result = assistant.execute(plan)
    assert result["status"] == "partial"
    assert result["completed_modules"] == ["historical_performance"]
    assert result["skipped_modules"] == ["financial_analysis"]
    assert result["failed_modules"] == []
    assert "companies[1].financial_report" in result["missing_inputs"]
    assert result["results"]["historical_performance"] is not None
    assert result["results"]["financial_analysis"] is None
    assert {e["type"] for e in result["evidence"]} == {"historical_performance_metric"}
    assert any(f["type"] == "comparison" and f["metric"] == "cumulative_return" for f in result["findings"])
    assert result["verification"]["valid"] is True


def test_calculation_validation_errors(assistant):
    unknown = assistant.execute({
        "task_type": "financial_calculation",
        "calculation": "not_a_calculation",
        "inputs": {},
    })
    assert unknown["status"] == "failed"
    assert "unsupported_calculation" in error_codes(unknown)

    extra_param = assistant.execute({
        "task_type": "financial_calculation",
        "calculation": "wacc",
        "inputs": {
            "equity_value": 500, "debt_value": 300,
            "cost_of_equity": 0.1, "cost_of_debt": 0.06, "tax_rate": 0.25,
            "unexpected": 1,
        },
    })
    assert extra_param["status"] == "failed"
    assert "unknown_calculation_parameters" in error_codes(extra_param)

    bad_unit = assistant.execute({
        "task_type": "financial_calculation",
        "calculation": "wacc",
        "inputs": {
            "equity_value": 500, "debt_value": 300,
            "cost_of_equity": 0.1, "cost_of_debt": 0.06, "tax_rate": 0.25,
        },
        "rate_unit": "bps",
    })
    assert bad_unit["status"] == "failed"
    assert "invalid_rate_unit" in error_codes(bad_unit)

    domain_error = assistant.execute({
        "task_type": "financial_calculation",
        "calculation": "wacc",
        "inputs": {
            "equity_value": 0, "debt_value": 0,
            "cost_of_equity": 0.1, "cost_of_debt": 0.06, "tax_rate": 0.25,
        },
    })
    assert domain_error["status"] == "failed"
    assert domain_error["failed_modules"] == ["financial_calculation"]
    assert "input_validation_error" in error_codes(domain_error)
    assert "strictly positive" in domain_error["errors"][0]["message"]
    assert domain_error["verification"]["valid"] is True


def test_company_scope_and_duplicate_validation(assistant):
    mixed = assistant.execute({"task_type": "company_comparison", "companies": ["AAA"]})
    assert mixed["status"] == "needs_input"
    assert "companies (at least two tickers required)" in mixed["missing_inputs"]

    too_many = assistant.execute({
        "task_type": "company_analysis",
        "companies": [
            {"ticker": "AAA", "financial_report": base_payload()},
            {"ticker": "BBB", "financial_report": base_payload()},
        ],
    })
    assert too_many["status"] == "failed"
    assert "invalid_company_count" in error_codes(too_many)

    duplicate = assistant.execute({
        "task_type": "company_comparison",
        "companies": [
            {"ticker": "AAA", "financial_report": base_payload()},
            {"ticker": "aaa", "financial_report": base_payload()},
        ],
    })
    assert duplicate["status"] == "failed"
    assert "duplicate_company" in error_codes(duplicate)

    ambiguous = assistant.execute({"task_type": "historical_performance", "companies": ["700", "0700.HK"]})
    assert ambiguous["status"] == "failed"
    assert "invalid_ticker" in error_codes(ambiguous)

    invalid_market = assistant.execute({
        "task_type": "company_comparison",
        "companies": [{"ticker": "AAA", "market": "JP"}, "BBB"],
    })
    assert invalid_market["status"] == "failed"
    assert "invalid_company_market" in error_codes(invalid_market)

    missing_ticker = assistant.execute({
        "task_type": "company_comparison",
        "companies": [{"finance_report": "x"}, "BBB"],
    })
    assert missing_ticker["status"] == "failed"
    assert "missing_company_ticker" in error_codes(missing_ticker)


def test_output_options_currency_validation(assistant):
    base = {
        "task_type": "financial_calculation",
        "calculation": "npv",
        "inputs": {"cash_flows": [-100, 60, 60], "rate": 0.1},
    }

    bad_format = copy.deepcopy(base)
    bad_format["output"] = {"format": "pdf"}
    assert "invalid_output_format" in error_codes(assistant.execute(bad_format))

    bad_language = copy.deepcopy(base)
    bad_language["output"] = {"format": "json", "language": "zh"}
    assert "unsupported_language" in error_codes(assistant.execute(bad_language))

    unknown_output = copy.deepcopy(base)
    unknown_output["output"] = {"format": "json", "template": "x"}
    assert "invalid_output" in error_codes(assistant.execute(unknown_output))

    bad_currency = {
        "task_type": "company_comparison",
        "companies": ["AAA", "BBB"],
        "comparison_currency": "EUR",
    }
    assert "invalid_comparison_currency" in error_codes(assistant.execute(bad_currency))

    bad_options = {
        "task_type": "company_comparison",
        "companies": ["AAA", "BBB"],
        "options": {"lookback_days": 30},
    }
    assert "invalid_options" in error_codes(assistant.execute(bad_options))

    bad_rate = {
        "task_type": "historical_performance",
        "companies": ["AAA", "BBB"],
        "risk_free_rate": "4%",
    }
    assert "invalid_risk_free_rate" in error_codes(assistant.execute(bad_rate))

    conflicting_rate = historical_plan()
    conflicting_rate["risk_free_rate"] = 0.03  # plan market_data has 0.04
    assert "conflicting_risk_free_rate" in error_codes(assistant.execute(conflicting_rate))


def test_file_path_security_and_extensions(assistant, tmp_path):
    base = tmp_path / "base"
    base.mkdir()
    outside = tmp_path / "outside.json"
    outside.write_text(json.dumps(base_payload()), encoding="utf-8")
    inside = base / "report.json"
    inside.write_text(json.dumps(base_payload()), encoding="utf-8")
    (base / "notes.txt").write_text("not a report", encoding="utf-8")

    traversal = assistant.execute({
        "task_type": "company_analysis",
        "companies": [{"ticker": "AAA", "financial_report": "../outside.json"}],
    }, base_dir=base)
    assert traversal["status"] == "failed"
    assert "path_outside_base_dir" in error_codes(traversal)
    assert "companies[0].financial_report" not in traversal["missing_inputs"]

    absolute_outside = assistant.execute({
        "task_type": "company_analysis",
        "companies": [{"ticker": "AAA", "financial_report": str(outside)}],
    }, base_dir=base)
    assert absolute_outside["status"] == "failed"
    assert "path_outside_base_dir" in error_codes(absolute_outside)

    bad_ext = assistant.execute({
        "task_type": "company_analysis",
        "companies": [{"ticker": "AAA", "financial_report": "notes.txt"}],
    }, base_dir=base)
    assert bad_ext["status"] == "failed"
    assert "unsupported_file_type" in error_codes(bad_ext)

    missing = assistant.execute({
        "task_type": "company_analysis",
        "companies": [{"ticker": "AAA", "financial_report": "missing.json"}],
    }, base_dir=base)
    assert missing["status"] == "needs_input"
    assert missing["missing_inputs"] == ["companies[0].financial_report"]
    assert any(item["code"] == "file_not_found" for item in missing["validation"]["input_issues"])

    url = assistant.execute({
        "task_type": "company_analysis",
        "companies": [{"ticker": "AAA", "financial_report": "https://example.com/report.pdf"}],
    }, base_dir=base)
    assert url["status"] == "failed"
    assert "invalid_file_path" in error_codes(url)

    # Market data paths are confined the same way.
    mkt = assistant.execute({
        "task_type": "historical_performance",
        "companies": ["AAA", "BBB"],
        "market_data": {"prices": {"AAA": str(outside), "BBB": str(outside)}},
    }, base_dir=base)
    assert mkt["status"] == "failed"
    assert "path_outside_base_dir" in error_codes(mkt)

    allowed = assistant.execute({
        "task_type": "company_analysis",
        "companies": [{"ticker": "AAA", "financial_report": "report.json"}],
    }, base_dir=base)
    assert allowed["status"] == "completed"


def test_malformed_financial_file_returns_structured_failure(assistant, tmp_path):
    base = tmp_path / "base"
    base.mkdir()
    (base / "broken.json").write_text("{not valid json", encoding="utf-8")
    plan = {
        "task_type": "company_analysis",
        "companies": [{"ticker": "AAA", "financial_report": "broken.json"}],
    }
    validation = assistant.validate_plan(plan, base_dir=base)
    assert validation["valid"] is True
    assert validation["missing_inputs"] == []
    result = assistant.execute(plan, base_dir=base)
    assert result["status"] == "failed"
    assert result["failed_modules"] == ["financial_analysis"]
    assert result["errors"] and result["errors"][0]["code"]
    assert "broken.json" in result["errors"][0]["message"] or "AAA" in result["errors"][0]["message"]
    assert result["evidence"] == [] and result["findings"] == []
    assert result["verification"]["valid"] is True


def test_validate_plan_is_read_only_and_structured(assistant):
    plan = {
        "request_id": "readonly-1",
        "task_type": "financial_calculation",
        "calculation": "npv",
        "inputs": {"cash_flows": [-100, 60, 60], "rate": 0.1},
    }
    summary = assistant.validate_plan(plan)
    assert summary["valid"] is True
    assert summary["request_id"] == "readonly-1"
    assert summary["normalized_plan"]["calculation"] == "npv"
    assert summary["steps"][0]["capability"] == "calculate_financial_metric"
    assert len(summary["steps"][0]["modules"]) == 1

    bad = assistant.validate_plan({"task_type": "unknown"})
    assert bad["valid"] is False
    assert bad["normalized_plan"] is None
    assert bad["errors"][0]["code"] == "unsupported_task_type"

    assert isinstance(FinancialResearchAssistant().get_capabilities()["capabilities"], list)
