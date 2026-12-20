"""Data-quality, incomplete-metric, currency and upstream-preservation tests."""
from __future__ import annotations

import copy

import pytest

from fra_helpers import (
    base_payload,
    benchmark_rows,
    company_analysis_plan,
    comparison_plan,
    error_codes,
    incomplete_debt_workbook,
    make_snapshot,
    price_rows,
    shift_periods,
    two_payloads,
)

from financial_research_assistant import FinancialResearchAssistant


def _hk_payload():
    return base_payload(
        company_name="Beta HK Ltd",
        currency="HKD",
        accounting_standard="HKFRS",
        revenue=2000.0,
        operating_income=400.0,
        net_income=280.0,
        eps=2.8,
        assets=2000.0,
        equity=1060.0,
        debt=700.0,
        cash=600.0,
        ocf=360.0,
        capex=100.0,
        da=80.0,
    )


def _mixed_plan(*, include_fx: bool):
    p_us = base_payload(company_name="Alpha US Inc.")
    p_hk = _hk_payload()
    market_data = {
        "snapshots": {
            "AAA": make_snapshot(price=42.0, currency="USD"),
            "0700.HK": make_snapshot(
                ticker="0700.HK", company_name="Beta HK Ltd", market="HK",
                price=280.0, currency="HKD", shares_outstanding=100.0,
            ),
        }
    }
    plan = {
        "task_type": "company_comparison",
        "companies": [
            {"ticker": "AAA", "market": "US", "financial_report": p_us},
            {"ticker": "0700.HK", "market": "HK", "financial_report": p_hk},
        ],
        "market_data": market_data,
    }
    if include_fx:
        market_data["fx_rates"] = [{
            "source_currency": "HKD", "target_currency": "USD", "rate": 0.128,
            "rate_date": "2025-12-31", "source": "synthetic test rate",
        }]
        plan["comparison_currency"] = "USD"
    return plan


def test_incomplete_debt_single_company_analysis(assistant, tmp_path):
    workbook = incomplete_debt_workbook(tmp_path)
    plan = {
        "task_type": "company_analysis",
        "companies": [{"ticker": "AAA", "financial_report": workbook.name}],
        "output": {"format": "markdown", "language": "en"},
    }
    result = assistant.execute(plan, base_dir=tmp_path)
    assert result["status"] == "completed"
    assert result["completed_modules"] == ["financial_analysis"]
    assert result["verification"]["valid"] is True
    assert result["errors"] == []

    evidence = {e["metric"]: e for e in result["evidence"] if e["company"] == "AAA"}
    for metric in ("debt_to_equity", "debt_to_assets"):
        record = evidence[metric]
        assert record["status"] == "incomplete"
        assert record["value"] is None
        assert record["reason"]
        assert "incomplete" in record["reason"].lower()
        assert "short_term_debt" in record["reason"]
        assert record["provisional_value"] > 0
        assert record["incomplete_input"] == "total_debt"
        assert record["missing_components"] == ["short_term_debt"]
    assert evidence["debt_to_equity"]["provisional_value"] == pytest.approx(300000.0 / 580000.0)
    assert evidence["current_ratio"]["status"] == "computed"

    for metric in ("debt_to_equity", "debt_to_assets"):
        matching = [f for f in result["findings"] if f.get("metric") == metric]
        assert len(matching) == 1
        assert matching[0]["type"] == "limitation"
        assert matching[0]["status"] == "limited"
        assert not any(f["type"] == "metric" and f["metric"] == metric for f in result["findings"])
        assert matching[0]["evidence_ids"] == [evidence[metric]["evidence_id"]]
        assert matching[0]["references"] == []

    markdown = assistant.generate_report(result)
    assert "Debt-to-equity" in markdown
    assert "short_term_debt" in markdown
    assert "Metrics that were not computed" in markdown
    assert "Deterministic report verification passed" in markdown


def test_accounting_standard_and_fx_caveats_preserved(assistant):
    result = assistant.execute(_mixed_plan(include_fx=True))
    assert result["status"] == "completed"
    assert result["completed_modules"] == ["financial_analysis", "valuation_analysis"]
    assert result["verification"]["valid"] is True
    assert result["errors"] == []

    # Accounting standard differences are recorded as comparison caveats.
    accounting_findings = [
        f for f in result["findings"]
        if any("Accounting standards differ" in item for item in (f.get("limitations") or []))
    ]
    assert accounting_findings
    assert any(f["metric"] == "roe" for f in accounting_findings)

    # FX conversion is explicit and traceable in the structured comparison row.
    valuation_comparisons = result["results"]["valuation_analysis"]["comparisons"]
    market_cap_row = valuation_comparisons["market_cap"]
    assert market_cap_row["status"] == "computed"
    conversions = market_cap_row["conversions"]
    assert "0700.HK" in conversions
    conversion = conversions["0700.HK"]
    assert conversion["source_currency"] == "HKD"
    assert conversion["target_currency"] == "USD"
    assert conversion["rate"] == pytest.approx(0.128)
    assert conversion["rate_date"] == "2025-12-31"
    assert conversion.get("rate_source") == "synthetic test rate"
    assert conversion.get("direction") or conversion.get("direction_label")

    # The market-cap comparison finding carries the conversion record and avoids mixing currencies.
    market_cap_finding = next(
        f for f in result["findings"] if f["type"] == "comparison" and f["metric"] == "market_cap"
    )
    assert "USD 4,200.00" in market_cap_finding["statement"]
    assert "HKD 28,000.00" in market_cap_finding["statement"]
    assert "FX conversion was applied" in " ".join(market_cap_finding["limitations"])
    assert market_cap_finding.get("conversions", {}).get("0700.HK", {}).get("rate") == pytest.approx(0.128)

    # Currency-bearing evidence always carries a currency label.
    for record in result["evidence"]:
        if record["unit"] == "currency":
            assert record["currency"] in ("USD", "HKD")
    market_caps = {e["company"]: e for e in result["evidence"] if e["metric"] == "market_cap"}
    assert market_caps["AAA"]["currency"] == "USD"
    assert market_caps["0700.HK"]["currency"] == "HKD"


def test_missing_fx_skips_currency_valuation_comparisons(assistant):
    result = assistant.execute(_mixed_plan(include_fx=False))
    assert result["status"] == "completed"
    assert result["completed_modules"] == ["financial_analysis", "valuation_analysis"]
    assert result["verification"]["valid"] is True
    assert result["errors"] == []

    for metric in ("market_cap", "enterprise_value", "revenue"):
        finding = next(
            f for f in result["findings"]
            if f.get("metric") == metric and f["type"] in ("comparison", "limitation")
        )
        assert finding["type"] == "limitation"
        assert finding["status"] == "limited"
        assert "Currencies differ" in finding["statement"] or "fx_rates" in finding["statement"]
    assert not any(
        f["type"] == "comparison" and f["metric"] == "market_cap" for f in result["findings"]
    )
    # Ratio comparisons that do not mix currencies remain supported.
    assert any(f["type"] == "comparison" and f["metric"] == "pe_ratio" and f["status"] == "supported" for f in result["findings"])


def test_incompatible_reporting_periods_are_not_comparable(assistant):
    p1 = base_payload(company_name="Alpha Test Inc.")
    p2 = base_payload(
        company_name="Beta Test Inc.", revenue=1500.0, net_income=190.0, eps=1.9,
        assets=1600.0, equity=800.0, debt=520.0, cash=420.0, ocf=240.0, capex=70.0, da=55.0,
    )
    shifted = shift_periods(copy.deepcopy(p2), 3)
    plan = {
        "task_type": "company_comparison",
        "companies": [
            {"ticker": "AAA", "financial_report": p1},
            {"ticker": "BBB", "financial_report": shifted},
        ],
    }
    result = assistant.execute(plan)
    assert result["status"] == "completed"
    assert result["verification"]["valid"] is True
    assert result["errors"] == []
    reporting = result["results"]["financial_analysis"]["reporting_periods"]
    assert reporting["status"] == "not_aligned"
    assert "No common reporting period" in reporting["reason"]
    assert any("Reporting periods are not aligned" in warning for warning in result["warnings"])
    assert not any(f["type"] == "comparison" and f["status"] == "supported" for f in result["findings"])
    limitations = [f for f in result["findings"] if f["type"] == "limitation"]
    assert len(limitations) >= 20
    assert all(f["status"] == "limited" for f in limitations)
    assert any("not_comparable" in f["statement"] and "No common reporting period" in f["statement"] for f in limitations)
    # Evidence for each company still preserves its own period and computed values.
    periods = {e["company"]: e["period"] for e in result["evidence"] if e["metric"] == "revenue"}
    assert periods == {"AAA": "FY2025", "BBB": "FY2022"}


def test_incomplete_debt_propagates_in_comparison(assistant, payloads):
    p1, p2 = payloads
    p1 = copy.deepcopy(p1)
    p1["statements"]["balance_sheet"]["fields"]["total_debt"]["incomplete"] = True
    p1["statements"]["balance_sheet"]["fields"]["total_debt"]["missing_components"] = ["short_term_debt"]
    plan = {
        "task_type": "company_comparison",
        "companies": [
            {"ticker": "AAA", "financial_report": p1},
            {"ticker": "BBB", "financial_report": p2},
        ],
    }
    result = assistant.execute(plan)
    assert result["status"] == "completed"
    assert result["verification"]["valid"] is True
    assert result["errors"] == []
    debt_evidence = {e["company"]: e for e in result["evidence"] if e["metric"] == "debt_to_equity"}
    assert debt_evidence["AAA"]["status"] == "incomplete"
    assert debt_evidence["AAA"]["value"] is None
    assert debt_evidence["AAA"]["provisional_value"] == pytest.approx(0.660377358490566)
    assert debt_evidence["BBB"]["status"] == "computed"
    assert debt_evidence["BBB"]["value"] == pytest.approx(0.65)

    debt_finding = next(f for f in result["findings"] if f.get("metric") == "debt_to_equity")
    assert debt_finding["type"] == "limitation"
    assert debt_finding["status"] == "limited"
    assert "incomplete" in debt_finding["statement"].lower()
    assert not any(
        f["type"] == "comparison" and f["metric"] == "debt_to_equity" and f["status"] == "supported"
        for f in result["findings"]
    )
    # Incomplete debt also propagates into enterprise-value valuation metrics when snapshots exist.
    assert debt_evidence["AAA"]["missing_components"] == ["short_term_debt"]


def test_negative_eps_skips_trailing_pe_with_reason(assistant, payloads):
    p1, p2 = payloads
    loss = copy.deepcopy(p1)
    loss["statements"]["income_statement"]["fields"]["net_income"]["values"]["FY2025"] = -50.0
    loss["statements"]["income_statement"]["fields"]["net_income"]["values"]["FY2024"] = -40.0
    loss["statements"]["income_statement"]["fields"]["basic_eps"]["values"]["FY2025"] = -0.5
    loss["statements"]["income_statement"]["fields"]["basic_eps"]["values"]["FY2024"] = -0.4
    market = {
        "snapshots": {
            "AAA": make_snapshot(),
            "BBB": make_snapshot(ticker="BBB", company_name="Beta Test Inc.", price=20.0),
        }
    }
    plan = comparison_plan(payloads=(loss, p2), market=market)
    result = assistant.execute(plan)
    assert result["status"] == "completed"
    assert result["verification"]["valid"] is True
    pe = {e["company"]: e for e in result["evidence"] if e["metric"] == "pe_ratio"}
    assert pe["AAA"]["status"] == "skipped"
    assert pe["AAA"]["value"] is None
    assert "non-positive" in pe["AAA"]["reason"].lower()
    assert pe["BBB"]["status"] == "computed"
    ey = {e["company"]: e for e in result["evidence"] if e["metric"] == "earnings_yield"}
    assert ey["AAA"]["status"] == "computed" and ey["AAA"]["value"] < 0
    pe_finding = next(f for f in result["findings"] if f.get("metric") == "pe_ratio")
    assert pe_finding["type"] == "limitation" and pe_finding["status"] == "limited"
    assert not any(
        f["type"] == "comparison" and f["metric"] == "pe_ratio" and f["status"] == "supported"
        for f in result["findings"]
    )


def test_upstream_warnings_and_validation_failures_preserved(assistant):
    payload = base_payload()
    payload["statements"]["balance_sheet"]["fields"]["total_assets"]["values"]["FY2025"] = 1234.0
    plan = {
        "task_type": "company_analysis",
        "companies": [{"ticker": "AAA", "financial_report": payload}],
        "analysis": {"profitability": True},
        "output": {"format": "markdown", "language": "en"},
    }
    result = assistant.execute(plan)
    assert result["status"] == "completed"
    assert result["verification"]["valid"] is True
    assert any("validation reported 1 failed check" in warning for warning in result["warnings"])
    assert any("balance_sheet_identity" in warning for warning in result["warnings"])
    upstream = result["validation"]["upstream"][0]
    assert upstream["skill"] == "financial-statement-analyzer"
    assert upstream["summary"]["fail"] == 1
    assert len(upstream["failed_checks"]) == 1
    assert upstream["failed_checks"][0]["check"] == "balance_sheet_identity"
    assert upstream["failed_checks"][0]["period"] == "FY2025"
    markdown = assistant.generate_report(result)
    assert "balance_sheet_identity" in markdown
    assert "Upstream validation records" in markdown
    assert "Deterministic report verification passed" in markdown


def test_upstream_missing_data_and_limitations_preserved(assistant):
    payload = base_payload()
    result = assistant.execute(company_analysis_plan(payload))
    assert result["status"] == "completed"
    assert result["missing_data"]
    assert all(item["upstream"] == "financial_statement_analyzer" for item in result["missing_data"])
    assert any(item.get("field") == "research_and_development_expenses" for item in result["missing_data"])
    upstream_analysis = result["results"]["financial_analysis"]["companies"]["AAA"]
    assert upstream_analysis["missing_data"]
    assert len(result["limitations"]) >= 7 + len(upstream_analysis["limitations"])
    # Upstream limitations are stored with the ticker prefix.
    prefixed = [item for item in result["limitations"] if item.startswith("[AAA] ")]
    assert len(prefixed) == len(upstream_analysis["limitations"])
    markdown = assistant.generate_report(result)
    assert "Metrics that were not computed" in markdown or "Skipped" in markdown or "missing" in markdown.lower()
    assert "Limitations and conventions" in markdown
