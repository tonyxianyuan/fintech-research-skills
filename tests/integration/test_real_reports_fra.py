"""Optional real-world GH/TEM integration test for the Financial Research Assistant.

Requires local annual reports under tests/fixtures and --run-real-reports.
"""
from __future__ import annotations

import pathlib

import pytest

from conftest import FIXTURES, ROOT

from financial_research_assistant import FinancialResearchAssistant
from financial_statement_analyzer import FinancialStatementAnalyzer

pytestmark = pytest.mark.real_reports


def _supplied_line(markdown: str) -> str:
    lines = [line for line in markdown.splitlines() if line.startswith("- Local data supplied:")]
    assert len(lines) == 1
    return lines[0]


def test_guardant_tempus_real_report_comparison(monkeypatch):
    calls: list[tuple[str, str | None]] = []
    original = FinancialStatementAnalyzer.analyze

    def counting_analyze(self, path, *args, **kwargs):
        calls.append((str(path), kwargs.get("ticker")))
        return original(self, path, *args, **kwargs)

    monkeypatch.setattr(FinancialStatementAnalyzer, "analyze", counting_analyze)

    assistant = FinancialResearchAssistant()
    plan = {
        "request_id": "integration-GH-TEM-fundamentals",
        "task_type": "company_comparison",
        "companies": [
            {"ticker": "GH", "name": "Guardant Health, Inc.", "market": "US",
             "financial_report": "guardant/annual_report.pdf"},
            {"ticker": "TEM", "name": "Tempus AI, Inc.", "market": "US",
             "financial_report": "tempus/annual_report.pdf"},
        ],
        "output": {"format": "markdown", "language": "en"},
        "licensing": [{
            "scope": "local_integration_test_only",
            "source_name": "User-supplied annual reports kept outside public version control",
            "license_verified": False,
        }],
    }
    result = assistant.execute(plan, base_dir=FIXTURES)

    # Correct capabilities and no duplicate statement parsing.
    assert result["status"] == "completed"
    assert result["completed_modules"] == ["financial_analysis"]
    assert result["skipped_modules"] == []
    assert result["failed_modules"] == []
    assert [step["capability"] for step in result["execution"]["steps"]] == ["compare_companies"]
    assert result["results"]["valuation_analysis"] is None
    assert result["results"]["historical_performance"] is None
    assert len(calls) == 2
    assert {ticker for _, ticker in calls} == {"GH", "TEM"}

    # No requested valuation and no market data => no not_requested downgrade or snapshot warnings.
    sources = result["data_sources"]
    assert all(record["status"] == "provided" for record in sources["financial_statements"].values())
    for key in ("market_snapshots", "price_history", "benchmarks"):
        assert all(record["status"] == "not_requested" for record in sources[key].values())
    assert not any(item.get("scope") == "market_snapshot" for item in result["missing_data"])
    assert not any(
        "market snapshot" in warning.lower() or "valuation comparison is skipped" in warning.lower()
        for warning in result["warnings"]
    )

    # Financial correctness: negative equity and incomplete debt remain explicit.
    evidence = {(item["company"], item["metric"]): item for item in result["evidence"]}
    assert evidence[("GH", "revenue")]["value"] == pytest.approx(982_021_000.0)
    assert evidence[("GH", "revenue_growth")]["value"] == pytest.approx(0.3288223800296611)
    assert evidence[("TEM", "revenue")]["value"] == pytest.approx(1_271_789_000.0)
    assert evidence[("GH", "roe")]["status"] == "skipped"
    assert evidence[("GH", "roe")]["value"] is None
    assert "negative equity" in evidence[("GH", "roe")]["reason"].lower()
    assert evidence[("GH", "debt_to_equity")]["status"] == "skipped"
    assert evidence[("GH", "debt_to_equity")]["value"] is None
    assert evidence[("TEM", "roe")]["status"] == "computed"
    assert evidence[("TEM", "roe")]["value"] == pytest.approx(-0.8948097833529621)

    for ticker in ("GH", "TEM"):
        for metric in ("debt_to_assets",):
            record = evidence[(ticker, metric)]
            assert record["status"] == "incomplete"
            assert record["value"] is None
            assert record["provisional_value"] is not None and record["provisional_value"] > 0
            assert record["incomplete_input"] == "total_debt"
            assert "short_term_debt" in record["missing_components"]
            assert "short_term_debt" in record["reason"]
    temp_dte = evidence[("TEM", "debt_to_equity")]
    assert temp_dte["status"] == "incomplete"
    assert temp_dte["value"] is None
    assert temp_dte["provisional_value"] == pytest.approx(2.52277103186072)

    # No market values are generated when market data was not supplied.
    metrics = {item["metric"] for item in result["evidence"]}
    assert not ({"market_cap", "pe_ratio", "pb_ratio", "ps_ratio", "enterprise_value", "ev_ebitda"} & metrics)
    assert all(
        item.get("type") != "valuation_metric"
        for item in result["evidence"]
    )

    # Negative margin/coverage comparisons remain neutral or risk observations, never advantages.
    strengths = [f for f in result["findings"] if f["type"] == "relative_strength"]
    assert not any(f["metric"] in {"operating_margin", "net_margin", "interest_coverage"} for f in strengths)
    for finding in strengths:
        assert finding["classification"] == "relative_financial_advantage"
        referenced = [
            next(item for item in result["evidence"] if item["evidence_id"] == ref["evidence_id"])
            for ref in finding["references"]
        ]
        assert all(item["value"] > 0 for item in referenced)
    comparisons = [f for f in result["findings"] if f["type"] == "comparison" and f["status"] == "supported"]
    assert any(f["metric"] == "operating_margin" for f in comparisons)
    assert all(f["classification"] == "neutral_observation" for f in comparisons)
    risks = [f for f in result["findings"] if f["type"] == "risk_observation"]
    assert any(f["metric"] == "interest_coverage" for f in risks)
    assert all(f["classification"] == "financial_risk_observation" for f in risks)

    # Traceability and verification.
    assert result["verification"]["valid"] is True
    assert result["errors"] == []
    assert len(result["evidence"]) >= 40
    supported = [f for f in result["findings"] if f["status"] == "supported"]
    evidence_ids = {item["evidence_id"] for item in result["evidence"]}
    for finding in result["findings"]:
        assert finding["evidence_ids"]
        assert set(finding["evidence_ids"]) <= evidence_ids
    for finding in supported:
        assert all(
            next(item for item in result["evidence"] if item["evidence_id"] == ref["evidence_id"])["status"] == "computed"
            for ref in finding["references"]
        )
    # Real provenance pages/labels are preserved (no fabricated sources).
    gh_revenue = evidence[("GH", "revenue")]
    assert gh_revenue["source"]["document"] == "annual_report.pdf"
    assert gh_revenue["source"]["pages"] == [103]
    assert gh_revenue["sources"][0]["page"] == 103
    assert gh_revenue["sources"][0]["raw_label"] == "Revenue"
    assert gh_revenue["sources"][0]["raw_value"] == "982,021"

    markdown = assistant.generate_report(result, format="markdown")
    assert _supplied_line(markdown) == "- Local data supplied: financial_statements (GH, TEM)"
    assert "market_snapshots" not in _supplied_line(markdown)
    assert "price_history" not in _supplied_line(markdown)
    assert "benchmarks" not in _supplied_line(markdown)
    assert "## 1. Executive Summary" in markdown
    assert "No market snapshot was supplied" not in markdown
    assert "Key Strengths" not in markdown
    assert "Valuation Analysis" not in markdown
    assert "Negative equity" in markdown or "negative equity" in markdown
    assert "short_term_debt" in markdown
    assert "no investment recommendation" in markdown.lower() or "not investment advice" in markdown.lower()
    assert "Deterministic report verification passed" in markdown
    assert "Data sources" in markdown
    assert "annual_report.pdf" in markdown
