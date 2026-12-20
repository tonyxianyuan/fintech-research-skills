"""JSON and Markdown report tests for Stock Comparison results."""
from __future__ import annotations

import json

import pytest

from sc_helpers import (
    base_payload,
    benchmark_rows,
    fx_rate,
    make_snapshot,
    price_rows,
)

from stock_comparison import StockComparator, build_json, build_markdown


def _full_result(comparator):
    us = base_payload(company_name="Alpha Test Inc.")
    hk = base_payload(
        company_name="Beta HK Ltd", currency="HKD", accounting_standard="HKFRS",
        revenue=2000.0, operating_income=400.0, net_income=320.0, eps=3.2,
        assets=2000.0, equity=1060.0, debt=700.0, cash=600.0, ocf=360.0, capex=100.0, da=80.0,
    )
    snapshots = {
        "AAA": make_snapshot(
            price=42.0, shares_outstanding=100.0,
            licensing={"source_name": "synthetic local file", "license_name": "CC0 sample", "license_verified": True},
        ),
        "0700.HK": make_snapshot(ticker="700.HK", company_name="Beta HK Ltd", market="HK", price=280.0, currency="HKD", shares_outstanding=100.0, share_class="ordinary"),
    }
    return comparator.compare(
        ["AAA", "0700.HK"],
        financial_data={"AAA": us, "0700.HK": hk},
        market_data={
            "snapshots": snapshots,
            "prices": {
                "AAA": price_rows("AAA"),
                "0700.HK": price_rows("0700.HK", closes=[200.0, 205.0, 210.0, 208.0, 215.0, 212.0, 218.0], currency="HKD"),
            },
            "benchmarks": {"AAA": benchmark_rows()},
            "fx_rates": [fx_rate(source="synthetic test rate")],
            "risk_free_rate": 0.04,
        },
        comparison_currency="USD",
    )


def test_json_output_contract_keys_and_strict_json(comparator):
    result = _full_result(comparator)
    text = build_json(result)
    assert "NaN" not in text
    assert "Infinity" not in text
    parsed = json.loads(text)
    required = {
        "schema_version", "skill", "status", "generated_at", "mode", "analysis_scope", "options",
        "companies", "markets", "reporting_periods", "data_sources",
        "financial_metrics", "financial_comparisons",
        "valuation_metrics", "valuation_comparisons",
        "historical_performance_metrics", "historical_comparisons",
        "risk_metrics", "risk_comparisons", "comparison_results",
        "warnings", "missing_data", "validation", "limitations",
        "calculation_assumptions", "licensing", "capabilities",
    }
    assert required <= set(parsed)
    assert parsed["status"] == "ok"
    assert parsed["mode"] == "fundamentals_and_historical_performance"
    statuses = {"computed", "skipped", "incomplete", "not_comparable", "invalid_input"}
    for company in parsed["companies"]:
        assert {"ticker", "name", "market", "accounting_standard", "reporting_currency", "data_available"} <= set(company)
    for category_rows in parsed["financial_comparisons"].values():
        for row in category_rows.values():
            assert row["status"] in statuses
            assert {"metric", "label", "display", "unit", "values", "differences", "comparison", "caveats", "company_status"} <= set(row)
            assert row["comparison"]["computed_companies"]
            if row["status"] != "computed":
                assert row["reason"]
    for section in ("valuation_comparisons",):
        for row in parsed[section].values():
            assert row["status"] in statuses
            if row["status"] != "computed":
                assert row["reason"]
    for ticker, bundle in parsed["financial_metrics"].items():
        for metric, entry in bundle["metrics"].items():
            assert entry["status"] in statuses, (ticker, metric)
            assert {"status", "value", "reason", "formula", "inputs", "sources", "method"} <= set(entry)
            if entry["status"] != "computed":
                assert entry["reason"], (ticker, metric)
                assert entry["value"] is None
    # Methodology metadata is exposed for downstream Skills.
    assert parsed["capabilities"]["offline_only"] is True
    assert parsed["capabilities"]["network_access"] is False
    assert parsed["reporting_periods"]["status"] == "aligned"
    assert parsed["markets"] == {"AAA": "US", "0700.HK": "HK"}


def test_markdown_report_contains_all_twelve_sections_in_order(comparator):
    result = _full_result(comparator)
    markdown = build_markdown(result)
    headings = [
        "## 1. Executive Summary",
        "## 2. Company Overview",
        "## 3. Financial Performance Comparison",
        "## 4. Profitability Comparison",
        "## 5. Liquidity and Leverage Comparison",
        "## 6. Cash Flow Comparison",
        "## 7. Valuation Comparison",
        "## 8. Historical Stock Performance",
        "## 9. Risk Comparison",
        "## 10. Key Differences",
        "## 11. Data Quality and Limitations",
        "## 12. Sources and Methodology",
    ]
    positions = [markdown.find(heading) for heading in headings]
    assert all(position != -1 for position in positions), positions
    assert positions == sorted(positions)
    # Factual observations and interpretation prompts are separated, with disclaimers.
    assert "Factual observation:" in markdown
    assert "Interpretation prompt (not advice):" in markdown
    assert "not investment advice" in markdown
    assert "strong buy" not in markdown.lower()
    assert "recommend buying" not in markdown.lower()
    # Accounting differences and FX conversions are visible.
    assert "Accounting standards differ" in markdown
    assert "FX conversions used for valuation" in markdown
    assert "1 HKD = 0.128 USD" in markdown
    assert "synthetic test rate" in markdown
    # Licensing metadata table and notice.
    assert "Licensing metadata" in markdown
    assert "CC0 sample" in markdown
    assert "unknown" in markdown
    assert "Licensing metadata is recorded as supplied by the user" in markdown
    # Formatting conventions.
    assert "42.00%" not in markdown  # gross margin is 40.00%
    assert "40.00%" in markdown
    assert "30.00x" in markdown
    assert "USD 4,200.00" in markdown


def test_fundamentals_only_report_omits_historical_and_risk_sections(comparator, payload_aaa, payload_bbb):
    result = comparator.compare(
        ["AAA", "BBB"],
        financial_data={"AAA": payload_aaa, "BBB": payload_bbb},
        market_data={"snapshots": {"AAA": make_snapshot(), "BBB": make_snapshot(ticker="BBB", price=20.0)}},
        mode="fundamentals",
    )
    markdown = build_markdown(result)
    for heading in (
        "## 3. Financial Performance Comparison",
        "## 4. Profitability Comparison",
        "## 5. Liquidity and Leverage Comparison",
        "## 6. Cash Flow Comparison",
        "## 7. Valuation Comparison",
    ):
        assert heading in markdown
    assert "## 8. Historical Stock Performance" not in markdown
    assert "## 9. Risk Comparison" not in markdown
    assert "## 10. Key Differences" in markdown
    assert "## 11. Data Quality and Limitations" in markdown
    assert "## 12. Sources and Methodology" in markdown


def test_fundamentals_without_snapshots_omits_valuation_section(comparator, payload_aaa, payload_bbb):
    result = comparator.compare(
        ["AAA", "BBB"], financial_data={"AAA": payload_aaa, "BBB": payload_bbb}, mode="fundamentals",
    )
    markdown = build_markdown(result)
    assert "## 7. Valuation Comparison" not in markdown
    assert "## 3. Financial Performance Comparison" in markdown
    assert "No market snapshot was supplied" in markdown


def test_historical_only_report_omits_fundamental_sections(comparator):
    result = comparator.compare(
        ["AAA", "BBB"],
        market_data={
            "prices": {
                "AAA": price_rows("AAA"),
                "BBB": price_rows("BBB", closes=[20.0, 20.5, 20.1, 20.8, 20.6, 21.0, 21.2]),
            },
            "risk_free_rate": 0.04,
        },
        mode="historical_performance",
    )
    markdown = build_markdown(result)
    for heading in (
        "## 3. Financial Performance Comparison",
        "## 4. Profitability Comparison",
        "## 5. Liquidity and Leverage Comparison",
        "## 6. Cash Flow Comparison",
        "## 7. Valuation Comparison",
    ):
        assert heading not in markdown
    assert "## 8. Historical Stock Performance" in markdown
    assert "## 9. Risk Comparison" in markdown
    assert "## 11. Data Quality and Limitations" in markdown
    assert "Pairwise return correlation" in markdown


def test_report_shows_skipped_reasons_and_missing_data(comparator, payload_aaa, payload_bbb):
    bad_snapshot = make_snapshot(price=0.0)
    result = comparator.compare(
        ["AAA", "BBB"],
        financial_data={"AAA": payload_aaa, "BBB": payload_bbb},
        market_data={"snapshots": {"AAA": bad_snapshot, "BBB": make_snapshot(ticker="BBB", price=20.0)}},
        mode="fundamentals",
    )
    markdown = build_markdown(result)
    assert "n/a" in markdown
    assert "non_positive_price" in markdown
    assert "Market snapshot is invalid" in markdown
    assert "Validation and data-quality issues" in markdown or "Validation summary" in markdown


def test_licensing_unknown_values_stay_unknown(comparator, payload_aaa, payload_bbb):
    result = comparator.compare(
        ["AAA", "BBB"],
        financial_data={"AAA": payload_aaa, "BBB": payload_bbb},
        market_data={"snapshots": {"AAA": make_snapshot(), "BBB": make_snapshot(ticker="BBB", price=20.0)}},
        mode="fundamentals",
    )
    metadata = result["licensing"]["metadata"]
    snapshot_records = [record for record in metadata if record["scope"] == "market_snapshot"]
    assert len(snapshot_records) == 2
    for record in snapshot_records:
        assert record["status"] == "unknown"
        for field in ("source_name", "license_name", "usage_scope", "redistribution_allowed", "commercial_use_allowed", "license_verified"):
            assert record[field] is None
        assert record["licensing_source"] == "not_provided"
    assert "does not determine, infer or grant redistribution rights" in result["licensing"]["notice"]
    # User-supplied licensing metadata is preserved, including explicit false values.
    result_supplied = comparator.compare(
        ["AAA", "BBB"],
        financial_data={"AAA": payload_aaa, "BBB": payload_bbb},
        market_data={
            "snapshots": {"AAA": make_snapshot(), "BBB": make_snapshot(ticker="BBB", price=20.0)},
            "licensing": [{
                "scope": "financial_statements", "ticker": "AAA",
                "source_name": "local filing copy", "license_name": "internal review",
                "redistribution_allowed": False, "commercial_use_allowed": None, "license_verified": False,
            }],
        },
        mode="fundamentals",
    )
    supplied = [record for record in result_supplied["licensing"]["metadata"] if record.get("scope") == "financial_statements" and record.get("ticker") == "AAA"]
    assert supplied
    record = supplied[-1]
    assert record["status"] == "provided"
    assert record["redistribution_allowed"] is False
    assert record["commercial_use_allowed"] is None  # unknown stays unknown
    assert record["license_verified"] is False
    assert record["licensing_source"] == "user_supplied"


def test_json_serializable_with_zero_volatility_and_empty_sections(comparator):
    result = comparator.compare(
        ["AAA", "BBB"],
        market_data={
            "prices": {
                "AAA": price_rows("AAA", closes=[30.0, 30.0, 30.0, 30.0]),
                "BBB": price_rows("BBB", closes=[20.0, 20.5, 20.1, 20.8]),
            },
        },
        mode="historical_performance",
    )
    text = build_json(result)
    parsed = json.loads(text)
    assert parsed["risk_metrics"]["AAA"]["annualized_volatility"]["value"] == pytest.approx(0.0)
    assert parsed["risk_metrics"]["AAA"]["sharpe_ratio"]["status"] == "skipped"
    markdown = build_markdown(parsed)
    assert "## 9. Risk Comparison" in markdown


def test_calculation_assumptions_and_limitations_are_reported(comparator):
    result = _full_result(comparator)
    assumptions = " ".join(result["calculation_assumptions"])
    assert "no network request" in assumptions
    assert "365.25" in assumptions
    assert "252" in assumptions
    assert "1 source_currency = rate target_currency" in assumptions
    limitations = " ".join(result["limitations"])
    assert "offline" in limitations.lower()
    assert "Financial Statement Analyzer" in limitations
