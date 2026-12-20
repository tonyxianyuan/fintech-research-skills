"""Release-remediation regressions: data availability, provenance merge,
cautious relative interpretation and warning distinction."""
from __future__ import annotations

import copy
import json

import pytest

from fra_helpers import (
    benchmark_rows,
    comparison_plan,
    comprehensive_plan,
    full_market_data,
    historical_plan,
    make_snapshot,
    price_rows,
    two_payloads,
    base_payload,
)

from financial_research_assistant import FinancialResearchAssistant, build_json
from financial_research_assistant.executor import (
    ExecutionContext,
    _data_source_conflict_warning,
    _merge_data_sources,
)


def _supplied_line(markdown: str) -> str:
    lines = [line for line in markdown.splitlines() if line.startswith("- Local data supplied:")]
    assert len(lines) == 1
    return lines[0]


def _outcome(data_sources: dict) -> dict:
    return {
        "status": "completed",
        "modules": {},
        "results": {},
        "warnings": [],
        "limitations": [],
        "missing_data": [],
        "missing_inputs": [],
        "input_issues": [],
        "errors": [],
        "assumptions": [],
        "data_sources": copy.deepcopy(data_sources),
        "upstream_validation": [],
        "company_summaries": [],
        "licensing": None,
    }


# ---------------------------------------------------------------------------
# 1. Markdown and JSON data-availability agreement
# ---------------------------------------------------------------------------

def test_no_market_data_financial_statements_only_is_not_advertised_as_market_data(assistant, payloads):
    plan = comparison_plan(payloads=payloads)  # no market_data, default fundamentals only
    result = assistant.execute(plan)
    assert result["status"] == "completed"
    assert result["completed_modules"] == ["financial_analysis"]
    assert result["results"]["valuation_analysis"] is None
    assert result["results"]["historical_performance"] is None

    sources = result["data_sources"]
    assert all(record["status"] == "provided" for record in sources["financial_statements"].values())
    for key in ("market_snapshots", "price_history", "benchmarks"):
        assert all(record["status"] == "not_requested" for record in sources[key].values())
    assert all(item.get("scope") != "market_snapshot" for item in result["missing_data"])
    assert not any(item.get("scope") == "valuation_metric" for item in result["missing_data"])
    assert not any("valuation" in warning.lower() or "snapshot" in warning.lower() for warning in result["warnings"])

    markdown = assistant.generate_report(result, format="markdown")
    assert _supplied_line(markdown) == "- Local data supplied: financial_statements (AAA, BBB)"
    assert "market_snapshots" not in _supplied_line(markdown)
    assert "price_history" not in _supplied_line(markdown)
    assert "benchmarks" not in _supplied_line(markdown)
    assert "Valuation Analysis" not in [line.split(". ", 1)[-1] for line in markdown.splitlines() if line.startswith("## ")]
    assert json.loads(build_json(result))["data_sources"] == sources


def test_company_analysis_financial_statements_only_has_no_market_warning(assistant):
    result = assistant.execute({
        "task_type": "company_analysis",
        "companies": [{"ticker": "AAA", "financial_report": base_payload()}],
    })
    assert result["status"] == "completed"
    assert result["warnings"] == []
    assert result["data_sources"]["financial_statements"]["AAA"]["status"] == "provided"
    markdown = assistant.generate_report(result)
    assert _supplied_line(markdown) == "- Local data supplied: financial_statements (AAA)"


def test_partial_market_data_lists_only_provided_snapshot_ticker(assistant, payloads):
    market = {
        "snapshots": {"AAA": make_snapshot()},
        "fx_rates": [
            {"source_currency": "HKD", "target_currency": "USD", "rate": 0.128,
             "rate_date": "2025-12-31", "source": "synthetic test rate"},
        ],
    }
    plan = comparison_plan(
        payloads=payloads,
        market=market,
        analysis={"profitability": True, "valuation": True},
    )
    result = assistant.execute(plan)
    assert result["status"] == "completed"
    assert result["completed_modules"] == ["financial_analysis", "valuation_analysis"]
    snapshots = result["data_sources"]["market_snapshots"]
    assert snapshots["AAA"]["status"] == "provided"
    assert snapshots["BBB"]["status"] == "unavailable"
    assert any("No market snapshot was supplied for BBB" in warning for warning in result["warnings"])

    markdown = assistant.generate_report(result)
    line = _supplied_line(markdown)
    assert "financial_statements (AAA, BBB)" in line
    assert "market_snapshots (AAA)" in line
    assert "market_snapshots (AAA, BBB)" not in line
    assert "price_history" not in line and "benchmarks" not in line
    assert "fx_rates (1 record(s))" in line


def test_complete_market_data_lists_all_supplied_sources(assistant, payloads):
    market = full_market_data()
    market["benchmarks"]["BBB"] = benchmark_rows(ticker="BBB")
    plan = comprehensive_plan(payloads=payloads, market=market)
    result = assistant.execute(plan)
    assert result["status"] == "completed"
    assert result["completed_modules"] == [
        "financial_analysis", "valuation_analysis", "historical_performance", "risk_analysis",
    ]
    sources = result["data_sources"]
    assert all(record["status"] == "provided" for record in sources["financial_statements"].values())
    assert all(record["status"] == "provided" for record in sources["market_snapshots"].values())
    assert all(record["status"] == "ok" for record in sources["price_history"].values())
    assert all(record["status"] == "ok" for record in sources["benchmarks"].values())

    markdown = assistant.generate_report(result)
    line = _supplied_line(markdown)
    assert line == (
        "- Local data supplied: financial_statements (AAA, BBB); market_snapshots (AAA, BBB); "
        "price_history (AAA, BBB); benchmarks (AAA, BBB)"
    )


def test_historical_prices_only_lists_no_financial_or_snapshot_sources(assistant):
    result = assistant.execute(historical_plan())
    assert result["status"] == "completed"
    assert result["completed_modules"] == ["historical_performance", "risk_analysis"]
    sources = result["data_sources"]
    assert all(record["status"] == "not_requested" for record in sources["financial_statements"].values())
    assert all(record["status"] == "not_requested" for record in sources["market_snapshots"].values())
    assert all(record["status"] == "ok" for record in sources["price_history"].values())
    assert sources["benchmarks"]["AAA"]["status"] == "ok"
    assert sources["benchmarks"]["BBB"]["status"] == "unavailable"
    markdown = assistant.generate_report(result)
    assert _supplied_line(markdown) == "- Local data supplied: price_history (AAA, BBB); benchmarks (AAA)"
    assert not any("snapshot" in warning.lower() or "valuation" in warning.lower() for warning in result["warnings"])


# ---------------------------------------------------------------------------
# 2. Deterministic, order-safe provenance merge
# ---------------------------------------------------------------------------

def _fundamentals_sources() -> dict:
    return {
        "financial_statements": {
            "AAA": {"status": "provided", "type": "file", "file_name": "alpha.json",
                    "file_format": "json", "sha256": "sha-alpha"},
        },
        "market_snapshots": {
            "AAA": {"status": "provided", "source": "synthetic snapshot",
                    "observation_date": "2025-12-31"},
        },
        "price_history": {"AAA": {"status": "not_requested"}},
        "benchmarks": {"AAA": {"status": "not_requested"}},
    }


def _historical_sources() -> dict:
    return {
        "financial_statements": {"AAA": {"status": "not_requested"}},
        "market_snapshots": {"AAA": {"status": "not_requested"}},
        "price_history": {
            "AAA": {"status": "ok", "ticker": "AAA", "file_name": "alpha_prices.csv", "row_count": 7},
        },
        "benchmarks": {"AAA": {"status": "unavailable"}},
    }


@pytest.mark.parametrize("order", ["fundamentals_first", "historical_first"])
def test_merge_preserves_available_sources_in_either_order(order):
    sequence = (
        [_fundamentals_sources(), _historical_sources()]
        if order == "fundamentals_first"
        else [_historical_sources(), _fundamentals_sources()]
    )
    merged: dict = {}
    conflicts: list[dict] = []
    for incoming in sequence:
        conflicts.extend(_merge_data_sources(merged, incoming))
    assert conflicts == []
    assert merged["financial_statements"]["AAA"]["status"] == "provided"
    assert merged["financial_statements"]["AAA"]["file_name"] == "alpha.json"
    assert merged["financial_statements"]["AAA"]["sha256"] == "sha-alpha"
    assert merged["market_snapshots"]["AAA"]["status"] == "provided"
    assert merged["market_snapshots"]["AAA"]["observation_date"] == "2025-12-31"
    assert merged["price_history"]["AAA"]["status"] == "ok"
    assert merged["price_history"]["AAA"]["file_name"] == "alpha_prices.csv"
    assert merged["benchmarks"]["AAA"]["status"] == "unavailable"


def test_comprehensive_merge_keeps_provenance_consistent_with_completed_modules(assistant, payloads):
    market = full_market_data()
    result = assistant.execute(comprehensive_plan(payloads=payloads, market=market))
    assert result["status"] == "completed"
    assert "valuation_analysis" in result["completed_modules"]
    assert "financial_analysis" in result["completed_modules"]
    assert "historical_performance" in result["completed_modules"]
    sources = result["data_sources"]
    assert all(record["status"] == "provided" for record in sources["financial_statements"].values())
    assert all(record["status"] == "provided" for record in sources["market_snapshots"].values())
    assert all(record["status"] == "ok" for record in sources["price_history"].values())
    assert sources["benchmarks"]["AAA"]["status"] == "ok"
    evidence_types = {record["type"] for record in result["evidence"]}
    assert {"financial_metric", "valuation_metric", "historical_performance_metric", "risk_metric"} <= evidence_types
    assert not any("Source metadata conflict" in warning for warning in result["warnings"])


def test_partial_execution_keeps_available_sources_and_reports_missing_valuation(assistant, payloads):
    p1, p2 = payloads
    plan = comprehensive_plan(
        payloads=(p1, p2),
        market={"prices": {"AAA": price_rows("AAA"), "BBB": price_rows("BBB")}},
    )
    plan["analysis"] = {
        "profitability": True,
        "valuation": True,
        "historical_performance": True,
    }
    result = assistant.execute(plan)
    assert result["status"] == "partial"
    assert result["completed_modules"] == ["financial_analysis", "historical_performance"]
    assert result["skipped_modules"] == ["valuation_analysis"]
    assert result["failed_modules"] == []
    assert "market_data.snapshots" in result["missing_inputs"]
    sources = result["data_sources"]
    assert all(record["status"] == "provided" for record in sources["financial_statements"].values())
    assert all(record["status"] == "not_requested" for record in sources["market_snapshots"].values())
    assert all(record["status"] == "ok" for record in sources["price_history"].values())
    markdown = assistant.generate_report(result)
    line = _supplied_line(markdown)
    assert "financial_statements (AAA, BBB)" in line
    assert "price_history (AAA, BBB)" in line
    assert "market_snapshots" not in line
    assert "market_data.snapshots" in markdown


def test_conflicting_source_metadata_is_detected_logged_and_warned(assistant):
    first = {
        "financial_statements": {
            "AAA": {"status": "provided", "type": "file", "file_name": "alpha.json", "sha256": "sha-a"},
        },
    }
    second = {
        "financial_statements": {
            "AAA": {"status": "provided", "type": "file", "file_name": "conflicting.json", "sha256": "sha-b"},
        },
    }
    ctx = ExecutionContext(
        plan={"task_type": "comprehensive_research"},
        compiled={"valid": True, "task_type": "comprehensive_research"},
        calculator=assistant.calculator,
        statements=assistant.statements,
        comparison=assistant.comparison,
    )
    ctx.merge_outcome(_outcome(first))
    ctx.merge_outcome(_outcome(second))
    record = ctx.data_sources["financial_statements"]["AAA"]
    assert record["status"] == "provided"
    conflict_fields = {item["field"] for item in record["conflicts"]}
    assert {"file_name", "sha256"} <= conflict_fields
    conflict_by_field = {item["field"]: item for item in record["conflicts"]}
    assert conflict_by_field["file_name"]["kept"] == "alpha.json"
    assert conflict_by_field["file_name"]["conflicting"] == "conflicting.json"
    assert conflict_by_field["sha256"]["conflicting"] == "sha-b"
    matching_warnings = [warning for warning in ctx.warnings if "Source metadata conflict" in warning]
    assert matching_warnings
    combined = " ".join(matching_warnings)
    assert "alpha.json" in combined and "conflicting.json" in combined
    assert "sha-b" in combined and "not silently discarded" in combined
    assert "[data_sources] Source metadata conflict at financial_statements.AAA.file_name" in combined


def test_merge_does_not_downgrade_available_with_invalid_or_not_requested():
    merged: dict = {}
    assert _merge_data_sources(merged, _fundamentals_sources()) == []
    assert _merge_data_sources(merged, {
        "market_snapshots": {"AAA": {"status": "invalid_input", "reason": "bad snapshot"}},
        "price_history": {"AAA": {"status": "not_requested"}},
    }) == [
        {
            "path": "market_snapshots.AAA",
            "field": "status",
            "kept": "provided",
            "conflicting": "invalid_input",
            "resolution": "higher-availability or first-seen value kept; conflicting value preserved",
        }
    ]
    assert merged["market_snapshots"]["AAA"]["status"] == "provided"
    assert merged["market_snapshots"]["AAA"]["conflicts"][0]["field"] == "status"
    assert merged["price_history"]["AAA"]["status"] == "not_requested"


# ---------------------------------------------------------------------------
# 3. Cautious relative interpretation
# ---------------------------------------------------------------------------

def test_negative_margins_and_coverage_are_not_labelled_strengths(assistant):
    p1 = base_payload(
        company_name="Loss Alpha Inc.", operating_income=-200.0, net_income=-220.0,
        interest_expense=10.0,
    )
    p2 = base_payload(
        company_name="Loss Beta Inc.", operating_income=-80.0, net_income=-100.0,
        interest_expense=10.0,
    )
    plan = comparison_plan(payloads=(p1, p2))
    result = assistant.execute(plan)
    assert result["status"] == "completed"
    evidence = {(e["company"], e["metric"]): e for e in result["evidence"]}
    assert evidence[("AAA", "operating_margin")]["value"] < 0
    assert evidence[("BBB", "operating_margin")]["value"] < 0
    assert evidence[("AAA", "interest_coverage")]["value"] < 0
    assert evidence[("BBB", "interest_coverage")]["value"] < 0

    strengths = [f for f in result["findings"] if f["type"] == "relative_strength"]
    assert not any(f["metric"] in {"operating_margin", "interest_coverage", "net_margin"} for f in strengths)
    for finding in strengths:
        assert finding["classification"] == "relative_financial_advantage"
        assert "not an absolute strength rating" in finding["statement"]
    comparisons = [f for f in result["findings"] if f["type"] == "comparison" and f["status"] == "supported"]
    assert any(f["metric"] == "operating_margin" for f in comparisons)
    assert all(f["classification"] == "neutral_observation" for f in comparisons)
    risks = [f for f in result["findings"] if f["type"] == "risk_observation"]
    assert any(f["metric"] == "interest_coverage" for f in risks)
    assert all(f["classification"] == "financial_risk_observation" for f in risks)

    markdown = assistant.generate_report(result, format="markdown")
    titles = [line.split(". ", 1)[-1] for line in markdown.splitlines() if line.startswith("## ")]
    assert "Key Strengths" not in titles
    if "Relative Financial Advantages" in titles:
        section = markdown.split("Relative Financial Advantages", 1)[1].split("\n## ", 1)[0]
        assert "Operating margin" not in section
        assert "Interest coverage" not in section
    assert "Relative Financial Risks" in titles


def test_positive_relative_advantage_is_clearly_labelled_as_relative(assistant, payloads):
    result = assistant.execute(comprehensive_plan(payloads=payloads))
    strengths = [f for f in result["findings"] if f["type"] == "relative_strength"]
    assert strengths
    for finding in strengths:
        assert finding["basis"] == "relative_financial_advantage"
        assert finding["classification"] == "relative_financial_advantage"
        assert "not an absolute strength rating" in finding["statement"]
    markdown = assistant.generate_report(result)
    assert "Key Strengths" not in [line.split(". ", 1)[-1] for line in markdown.splitlines() if line.startswith("## ")]
    assert "Relative Financial Advantages" in markdown
    assert "not absolute strength ratings" in markdown


# ---------------------------------------------------------------------------
# 4. Requested vs unrequested warnings
# ---------------------------------------------------------------------------

def test_requested_but_unavailable_valuation_is_skipped_with_missing_input(assistant, payloads):
    plan = comparison_plan(
        payloads=payloads,
        analysis={"profitability": True, "valuation": True},
    )
    result = assistant.execute(plan)
    assert result["status"] == "partial"
    assert result["completed_modules"] == ["financial_analysis"]
    assert result["skipped_modules"] == ["valuation_analysis"]
    assert result["failed_modules"] == []
    assert "market_data.snapshots" in result["missing_inputs"]
    assert all(record["status"] == "not_requested" for record in result["data_sources"]["market_snapshots"].values())
    assert not any("No market snapshot was supplied" in warning for warning in result["warnings"])
    markdown = assistant.generate_report(result)
    assert "market_data.snapshots" in markdown
    assert "Skipped modules: valuation_analysis" in markdown or "valuation_analysis" in markdown


def test_requested_but_invalid_snapshot_warns_and_is_not_reported_as_supplied(assistant, payloads):
    market = {
        "snapshots": {
            "AAA": make_snapshot(price=0.0),
            "BBB": make_snapshot(ticker="BBB", company_name="Beta Test Inc.", price=20.0),
        },
    }
    plan = comparison_plan(
        payloads=payloads,
        market=market,
        analysis={"profitability": True, "valuation": True},
    )
    result = assistant.execute(plan)
    assert result["status"] == "completed"
    snapshots = result["data_sources"]["market_snapshots"]
    assert snapshots["AAA"]["status"] == "invalid_input"
    assert snapshots["BBB"]["status"] == "provided"
    assert any(
        "share price must be strictly positive" in warning.lower()
        or "validation reported 1 error" in warning.lower()
        for warning in result["warnings"]
    )
    markdown = assistant.generate_report(result)
    line = _supplied_line(markdown)
    assert "market_snapshots (BBB)" in line
    assert "market_snapshots (AAA, BBB)" not in line
    assert "market_snapshots (AAA)" not in line


# ---------------------------------------------------------------------------
# 5. Report limitation de-duplication (structured result remains complete)
# ---------------------------------------------------------------------------

def test_report_deduplicates_limitations_without_dropping_material_warnings(assistant, payloads):
    result = assistant.execute(comprehensive_plan(payloads=payloads))
    raw_limitations = result["limitations"]
    assert any(item.startswith("[stock_comparison] [AAA] No foreign exchange conversion is performed") for item in raw_limitations)
    assert any(item.startswith("[stock_comparison] [BBB] No foreign exchange conversion is performed") for item in raw_limitations)
    markdown = assistant.generate_report(result)
    limitations_section = markdown.split("Limitations and conventions:", 1)[1].split(
        "Deterministic report verification", 1,
    )[0]
    assert limitations_section.count("No foreign exchange conversion is performed") == 1
    assert "[AAA, BBB] No foreign exchange conversion is performed" in limitations_section
    assert limitations_section.count("The Skill operates offline on user-supplied data") == 1
    assert "Warnings:" in markdown
    assert any(warning in markdown for warning in result["warnings"])
