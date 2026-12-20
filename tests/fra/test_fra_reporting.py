"""Markdown and JSON report generation tests."""
from __future__ import annotations

import copy
import json
import re

import pytest

from fra_helpers import (
    base_payload,
    company_analysis_plan,
    historical_plan,
    two_payloads,
    comprehensive_plan,
)

from financial_research_assistant import (
    InputValidationError,
    ReportVerificationError,
    build_json,
    build_markdown,
)
from financial_research_assistant.validator import find_json_issues


def _headings(markdown: str) -> list[str]:
    return [line for line in markdown.splitlines() if line.startswith("## ")]


def _titles(markdown: str) -> list[str]:
    return [re.sub(r"^## \d+\. ", "", line) for line in _headings(markdown)]


def _assert_no_empty_sections(markdown: str) -> None:
    parts = re.split(r"(?m)^## \d+\. ", markdown)[1:]
    for part in parts:
        lines = [line.strip() for line in part.splitlines() if line.strip()]
        assert len(lines) >= 2, f"section appears empty: {part[:80]!r}"


def test_calculation_report_sections_and_values(assistant):
    result = assistant.execute({
        "task_type": "financial_calculation",
        "calculation": "wacc",
        "inputs": {
            "equity_value": 500.0, "debt_value": 300.0,
            "cost_of_equity": 0.10, "cost_of_debt": 0.06, "tax_rate": 0.25,
        },
    })
    markdown = assistant.generate_report(result)
    titles = _titles(markdown)
    assert titles == [
        "Executive Summary",
        "Research Scope and Methodology",
        "Calculation Results",
        "Research Conclusion",
        "Data Quality and Limitations",
        "Sources and Methodology",
    ]
    _assert_no_empty_sections(markdown)
    assert "0.079375 (7.94%)" in markdown
    assert "WACC = (E/V) * Re + (D/V) * Rd * (1 - tax_rate)" in markdown
    assert "| wacc |" in markdown
    assert "not investment advice" in markdown.lower()
    assert "Deterministic report verification passed" in markdown
    assert "No external datasets were used" in markdown or "calculation_inputs" in markdown
    for absent in ("Company Overview", "Profitability Analysis", "Valuation Analysis", "Historical Market Performance"):
        assert absent not in titles


def test_company_analysis_report_only_supported_sections(assistant):
    result = assistant.execute(company_analysis_plan(base_payload()))
    markdown = assistant.generate_report(result)
    titles = _titles(markdown)
    assert titles == [
        "Executive Summary",
        "Research Scope and Methodology",
        "Company Overview",
        "Financial Performance",
        "Profitability Analysis",
        "Liquidity and Leverage Analysis",
        "Cash Flow Analysis",
        "Research Conclusion",
        "Data Quality and Limitations",
        "Sources and Methodology",
    ]
    _assert_no_empty_sections(markdown)
    assert "Alpha Test Inc. (AAA)" in markdown
    assert "US GAAP" in markdown
    assert "USD" in markdown
    assert "29.35%" in markdown  # ROE display
    assert "3.24x" in markdown  # current ratio display
    assert "| Revenue |" in markdown or "| Revenue |" in markdown
    assert "Efficiency" not in titles
    assert "Valuation Analysis" not in titles
    assert "Historical Market Performance" not in titles
    assert "Comparative Analysis" not in titles
    assert "no investment recommendation" in markdown.lower()
    assert "no investment advice" in markdown.lower()
    assert result["verification"]["valid"] is True


def test_historical_only_report(assistant):
    result = assistant.execute(historical_plan())
    markdown = assistant.generate_report(result)
    titles = _titles(markdown)
    assert "Historical Market Performance" in titles
    assert "Valuation Analysis" not in titles
    assert "Profitability Analysis" not in titles
    assert "Financial Performance" not in titles
    assert "Calculation Results" not in titles
    assert "Comparative Analysis" in titles
    assert "Data Quality and Limitations" in titles
    assert "Sources and Methodology" in titles
    _assert_no_empty_sections(markdown)
    assert "Cumulative price return" in markdown
    assert "Pairwise correlations" in markdown
    assert "local-currency" in markdown.lower()


def test_comprehensive_report_contains_all_15_sections_and_formatted_values(assistant, payloads):
    result = assistant.execute(comprehensive_plan(payloads=payloads))
    assert result["status"] == "completed"
    markdown = assistant.generate_report(result)
    titles = _titles(markdown)
    expected = [
        "Executive Summary",
        "Research Scope and Methodology",
        "Company Overview",
        "Financial Performance",
        "Profitability Analysis",
        "Liquidity and Leverage Comparison",
        "Cash Flow Analysis",
        "Valuation Analysis",
        "Historical Market Performance",
        "Comparative Analysis",
        "Research Conclusion",
        "Data Quality and Limitations",
        "Sources and Methodology",
    ]
    # Relative sections are emitted only when gated relative findings exist.
    filtered = [
        title for title in titles
        if title not in ("Relative Financial Advantages", "Relative Financial Risks")
    ]
    assert filtered == expected
    relative_positions = [titles.index(name) for name in ("Relative Financial Advantages", "Relative Financial Risks") if name in titles]
    if relative_positions:
        assert all(titles.index("Comparative Analysis") < pos < titles.index("Research Conclusion") for pos in relative_positions)
    _assert_no_empty_sections(markdown)
    # Section numbering is sequential.
    numbers = [int(re.match(r"^## (\d+)\.", line).group(1)) for line in _headings(markdown)]
    assert numbers == list(range(1, len(numbers) + 1))
    # Formatted deterministic values appear correctly.
    from financial_research_assistant.report_builder import format_metric_value

    ev_by_key = {(e.get("company"), e.get("metric")): e for e in result["evidence"]}
    for ticker in ("AAA", "BBB"):
        for metric in ("roe", "gross_margin"):
            evidence = ev_by_key[(ticker, metric)]
            assert format_metric_value(evidence["value"], evidence["display"], evidence["unit"], evidence["currency"]) in markdown
        pe = ev_by_key[(ticker, "pe_ratio")]
        assert format_metric_value(pe["value"], pe["display"], pe["unit"], pe["currency"]) in markdown
        cap = ev_by_key[(ticker, "market_cap")]
        assert format_metric_value(cap["value"], cap["display"], cap["unit"], cap["currency"]) in markdown
    assert "Factual comparison" in markdown or "factual relative observation" in markdown.lower()
    assert "no investment recommendation" in markdown or "not an investment recommendation" in markdown
    assert "Deterministic report verification passed" in markdown
    assert "Licensing metadata" in markdown
    assert "### Unverified hypotheses" not in markdown
    # No raw non-finite tokens or Python None artifacts in the rendered Markdown.
    assert "NaN" not in markdown and "Infinity" not in markdown
    assert "| None |" not in markdown


def test_json_output_is_strict_and_round_trips(assistant, comprehensive_result):
    result = comprehensive_result
    assert find_json_issues(result) == []
    json_text = build_json(result)
    assert "NaN" not in json_text and "Infinity" not in json_text
    payload = json.loads(json_text)
    assert payload == result
    assert payload["verification"]["valid"] is True
    assert payload["evidence"] and payload["findings"]
    assert payload["results"]["financial_analysis"] is not None
    assert payload["results"]["valuation_analysis"] is not None
    assert payload["results"]["historical_performance"] is not None
    assert payload["results"]["risk_analysis"] is not None


def test_markdown_is_deterministic_and_report_json_alias(assistant, comprehensive_result):
    first = assistant.generate_report(comprehensive_result, format="markdown")
    second = build_markdown(comprehensive_result)
    assert first == second
    assert assistant.generate_report(comprehensive_result, format="json") == build_json(comprehensive_result)
    with pytest.raises(InputValidationError):
        assistant.generate_report(comprehensive_result, format="pdf")


def test_failed_and_needs_input_reports_are_structured(assistant):
    failed = assistant.execute({"task_type": "no_such_task"})
    markdown = assistant.generate_report(failed)
    assert "## 1. Executive Summary" in markdown
    assert "unsupported_task_type" in markdown
    assert "Structured errors:" in markdown
    assert "Profitability Analysis" not in markdown
    assert "Valuation Analysis" not in markdown
    assert failed["verification"]["valid"] is True
    assert json.loads(build_json(failed))["status"] == "failed"

    needs = assistant.execute({
        "task_type": "company_analysis",
        "companies": [{"ticker": "AAA"}],
    })
    assert needs["status"] == "needs_input"
    needs_md = assistant.generate_report(needs)
    assert "companies[0].financial_report" in needs_md
    assert "Missing inputs:" in needs_md
    assert "Deterministic report verification passed" in needs_md
    assert build_json(needs)


def test_report_rejects_invalid_claims(assistant, comprehensive_result):
    invalid = copy.deepcopy(comprehensive_result)
    finding = next(f for f in invalid["findings"] if f["status"] == "supported" and f["references"])
    finding["references"][0]["value"] = 0.0
    with pytest.raises(ReportVerificationError) as excinfo:
        assistant.generate_report(invalid)
    assert excinfo.value.details["errors"]
    assert any(
        err["code"] == "reference_value_mismatch" for err in excinfo.value.details["errors"]
    )

    invalid_hypothesis = copy.deepcopy(comprehensive_result)
    invalid_hypothesis["findings"].append({
        "finding_id": "F901", "type": "hypothesis", "status": "supported",
        "statement": "Unsupported claim presented as fact.", "companies": ["AAA"],
        "metric": None, "period": None, "evidence_ids": [], "references": [], "limitations": [], "basis": None,
    })
    with pytest.raises(ReportVerificationError):
        build_markdown(invalid_hypothesis)
