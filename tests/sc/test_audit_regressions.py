"""Final audit regression tests for financial correctness fixes."""
from __future__ import annotations

import socket

import pytest

from sc_helpers import (
    DEFAULT_DATES,
    base_payload,
    benchmark_rows,
    fx_rate,
    make_snapshot,
    price_rows,
    write_json_file,
)

from financial_calculator import Calculator
from financial_statement_analyzer import FinancialStatementAnalyzer
from stock_comparison import StockComparator
from stock_comparison.models import LICENSING_FIELDS


def _interim_payload(company_name: str, period_type: str) -> dict:
    """Build a synthetic interim payload with partial-year income and cash flow."""
    info = {
        "half_year": ("HY", "06-30"),
        "quarter": ("Q", "03-31"),
        "nine_months": ("9M", "09-30"),
    }[period_type]
    prefix, month_day = info
    payload = base_payload(
        company_name=company_name,
        revenue=500.0,
        operating_income=100.0,
        interest_expense=10.0,
        tax_expense=20.0,
        net_income=70.0,
        eps=0.7,
        assets=1000.0,
        equity=530.0,
        debt=350.0,
        cash=300.0,
        ocf=90.0,
        capex=25.0,
        da=20.0,
    )
    current_id = f"{prefix}2025"
    prior_id = f"{prefix}2024"
    mapping = {"FY2025": current_id, "FY2024": prior_id}
    payload["periods"] = [
        {
            "id": current_id, "fiscal_year": 2025, "period_type": period_type,
            "end_date": f"2025-{month_day}", "is_calendar_year": False,
        },
        {
            "id": prior_id, "fiscal_year": 2024, "period_type": period_type,
            "end_date": f"2024-{month_day}", "is_calendar_year": False,
        },
    ]
    for statement in payload["statements"].values():
        statement["periods"] = [mapping[period] for period in statement["periods"]]
        statement["fields"] = {
            field: {
                "values": {
                    mapping[period]: value
                    for period, value in entry["values"].items()
                }
            }
            for field, entry in statement["fields"].items()
        }
    return payload


def test_annual_period_trailing_pe_uses_reported_annual_eps(comparator):
    alpha = base_payload(company_name="Alpha Test Inc.")
    beta = base_payload(company_name="Beta Test Inc.", revenue=1500.0, net_income=190.0, eps=1.9)
    result = comparator.compare(
        ["AAA", "BBB"],
        financial_data={"AAA": alpha, "BBB": beta},
        market_data={"snapshots": {
            "AAA": make_snapshot(price=42.0),
            "BBB": make_snapshot(ticker="BBB", price=20.0),
        }},
        mode="fundamentals",
    )
    metrics = result["valuation_metrics"]["AAA"]["metrics"]
    pe = metrics["pe_ratio"]
    assert pe["status"] == "computed"
    assert pe["value"] == pytest.approx(42.0 / 1.4)
    assert pe["calculator"] == "pe_ratio"
    assert pe["period_type"] == "annual"
    assert pe["earnings_basis"] == "reported annual basic EPS (TTM not constructed)"
    assert metrics["earnings_yield"]["status"] == "computed"
    assert metrics["ps_ratio"]["status"] == "computed"
    assert metrics["ev_ebitda"]["status"] == "computed"


@pytest.mark.parametrize(
    ("period_type", "period_label"),
    [("half_year", "HY2025"), ("quarter", "Q2025"), ("nine_months", "9M2025")],
)
def test_flow_denominated_multiples_skip_interim_periods(comparator, period_type, period_label):
    interim = _interim_payload("Interim Co", period_type)
    peer = _interim_payload("Interim Peer", period_type)
    result = comparator.compare(
        ["AAA", "BBB"],
        financial_data={"AAA": interim, "BBB": peer},
        market_data={"snapshots": {
            "AAA": make_snapshot(price=42.0),
            "BBB": make_snapshot(ticker="BBB", price=20.0),
        }},
        mode="fundamentals",
    )
    metrics = result["valuation_metrics"]["AAA"]["metrics"]
    assert metrics["eps"]["status"] == "computed"
    assert metrics["eps"]["value"] == pytest.approx(0.7)
    for metric in ("pe_ratio", "earnings_yield", "ps_ratio", "ev_ebitda"):
        entry = metrics[metric]
        assert entry["status"] == "skipped", metric
        assert entry["value"] is None
        reason = entry["reason"].lower()
        assert "annual" in reason
        assert "ttm" in reason
        assert period_label.lower() in reason
    # Point-in-time and reported-period values remain available.
    assert metrics["pb_ratio"]["status"] == "computed"
    assert metrics["enterprise_value"]["status"] == "computed"
    assert metrics["enterprise_value"]["value"] == pytest.approx(42.0 * 100.0 + 350.0 - 300.0)
    assert metrics["enterprise_value"]["period_type"] == period_type
    # Both companies have the same interim period, so rows are skipped, not computed.
    for metric in ("pe_ratio", "earnings_yield", "ps_ratio", "ev_ebitda"):
        row = result["valuation_comparisons"][metric]
        assert row["status"] == "skipped"
        assert "annual" in row["reason"].lower()
        assert row["differences"] == {}


def test_ev_components_and_ev_ebitda_denominator_consistency(comparator):
    alpha = base_payload(company_name="Alpha Test Inc.", operating_income=210.0, da=45.0)
    beta = base_payload(company_name="Beta Test Inc.", revenue=1500.0)
    result = comparator.compare(
        ["AAA", "BBB"],
        financial_data={"AAA": alpha, "BBB": beta},
        market_data={"snapshots": {
            "AAA": make_snapshot(price=42.0),
            "BBB": make_snapshot(ticker="BBB", price=20.0),
        }},
        mode="fundamentals",
    )
    metrics = result["valuation_metrics"]["AAA"]["metrics"]
    ev = metrics["enterprise_value"]
    assert ev["status"] == "computed"
    assert ev["inputs"]["market_capitalization_reporting_currency"] == pytest.approx(4200.0)
    assert ev["inputs"]["total_debt"] == pytest.approx(350.0)
    assert ev["inputs"]["cash_and_cash_equivalents"] == pytest.approx(300.0)
    assert ev["value"] == pytest.approx(4200.0 + 350.0 - 300.0)
    ev_ebitda = metrics["ev_ebitda"]
    assert ev_ebitda["status"] == "computed"
    assert ev_ebitda["calculator"] == "ev_ebitda"
    assert ev_ebitda["periods_used"] == ["FY2025"]
    assert ev_ebitda["period_type"] == "annual"
    assert ev_ebitda["denominator_currency"] == "USD"
    assert ev_ebitda["operating_income"] == pytest.approx(210.0)
    assert ev_ebitda["depreciation_and_amortization"] == pytest.approx(45.0)
    assert ev_ebitda["ebitda"] == pytest.approx(255.0)
    expected = Calculator.calculate(
        "ev_ebitda", {"enterprise_value": 4250.0, "ebitda": 255.0},
    )["result"]["value"]
    assert ev_ebitda["value"] == pytest.approx(expected)


def test_negative_da_is_rejected_instead_of_silently_subtracted(comparator):
    alpha = base_payload(company_name="Negative D&A Co", da=-40.0)
    beta = base_payload(company_name="Beta Test Inc.", revenue=1500.0)
    result = comparator.compare(
        ["AAA", "BBB"],
        financial_data={"AAA": alpha, "BBB": beta},
        market_data={"snapshots": {
            "AAA": make_snapshot(price=42.0),
            "BBB": make_snapshot(ticker="BBB", price=20.0),
        }},
        mode="fundamentals",
    )
    metrics = result["valuation_metrics"]["AAA"]["metrics"]
    assert metrics["enterprise_value"]["status"] == "computed"
    ev_ebitda = metrics["ev_ebitda"]
    assert ev_ebitda["status"] == "skipped"
    assert "negative" in ev_ebitda["reason"].lower()
    assert "depreciation_and_amortization" in ev_ebitda["reason"]
    assert "D&A" in ev_ebitda["reason"]


def test_cross_currency_historical_comparison_and_risk_caveats(comparator):
    prices = {
        "AAA": price_rows("AAA", currency="USD"),
        "BBB": price_rows(
            "BBB", closes=[20.0, 20.5, 20.1, 20.8, 20.6, 21.0, 21.2], currency="HKD",
        ),
    }
    result = comparator.compare(
        ["AAA", "BBB"],
        market_data={
            "prices": prices,
            "benchmarks": {"AAA": benchmark_rows(currency="HKD")},
            "risk_free_rate": 0.04,
        },
        mode="historical_performance",
    )
    for metric in ("cumulative_return", "annualized_return"):
        row = result["historical_comparisons"]["metrics"][metric]
        assert row["status"] == "computed"
        assert row["currencies"] == {"AAA": "USD", "BBB": "HKD"}
        caveats = " ".join(row["caveats"])
        assert "local-currency" in caveats
        assert "Trading currencies differ" in caveats
        assert "AAA=USD" in caveats
        assert "BBB=HKD" in caveats
    meta = result["historical_performance_metrics"]["AAA"]["metrics"]["cumulative_return"]
    assert any("trading currency (USD)" in assumption for assumption in meta["assumptions"])

    relative = result["historical_comparisons"]["relative_performance"][0]
    assert relative["status"] == "computed"
    assert relative["base_currency"] == "USD"
    assert relative["company_currency"] == "HKD"
    assert any("Trading currencies differ" in caveat for caveat in relative["caveats"])
    assert any("local-currency" in caveat for caveat in relative["caveats"])

    beta = result["risk_metrics"]["AAA"]["beta"]
    assert beta["status"] == "computed"
    assert beta["company_currency"] == "USD"
    assert beta["benchmark_currency"] == "HKD"
    assert any(
        "benchmark 'BMK1'" in assumption and "USD" in assumption and "HKD" in assumption
        for assumption in beta["assumptions"]
    )
    correlation = result["risk_comparisons"]["correlations"][0]
    assert correlation["status"] == "computed"
    assert correlation["currencies"] == {"AAA": "USD", "BBB": "HKD"}
    assert any(
        "Trading currency of AAA (USD) differs from BBB (HKD)" in assumption
        for assumption in correlation["assumptions"]
    )
    risk_row = result["risk_comparisons"]["metrics"]["annualized_volatility"]
    assert any("Trading currencies differ" in caveat for caveat in risk_row["caveats"])


def test_unknown_trading_currency_is_flagged_in_historical_comparisons(comparator):
    minimal_b = [
        {"date": date, "ticker": "BBB", "close": close}
        for date, close in zip(DEFAULT_DATES, [20.0, 20.5, 20.1, 20.8, 20.6, 21.0, 21.2])
    ]
    result = comparator.compare(
        ["AAA", "BBB"],
        market_data={"prices": {"AAA": price_rows("AAA"), "BBB": minimal_b}},
        mode="historical_performance",
    )
    row = result["historical_comparisons"]["metrics"]["cumulative_return"]
    assert row["status"] == "computed"
    assert any("Trading currency is unknown for BBB" in caveat for caveat in row["caveats"])
    relative = result["historical_comparisons"]["relative_performance"][0]
    assert relative["base_currency"] == "USD"
    assert relative["company_currency"] is None
    assert any("Trading currency is unknown for BBB" in caveat for caveat in relative["caveats"])


def test_incomplete_total_debt_marks_debt_ratios_and_ev_incomplete(tmp_path, comparator):
    analyzer = FinancialStatementAnalyzer()
    path = write_json_file(tmp_path, "alpha.json", base_payload(company_name="Alpha Test Inc."))
    analysis = analyzer.analyze(path, ticker="AAA")
    debt_field = analysis["statements"]["balance_sheet"]["fields"]["total_debt"]
    debt_field["incomplete"] = True
    debt_field["missing_components"] = ["short_term_debt"]
    peer = base_payload(company_name="Beta Test Inc.", revenue=1500.0)
    result = comparator.compare(
        ["AAA", "BBB"],
        financial_data={"AAA": analysis, "BBB": peer},
        market_data={"snapshots": {
            "AAA": make_snapshot(price=42.0),
            "BBB": make_snapshot(ticker="BBB", price=20.0),
        }},
        mode="fundamentals",
    )
    metrics = result["financial_metrics"]["AAA"]["metrics"]
    for metric, provisional in (
        ("debt_to_equity", 350.0 / 530.0),
        ("debt_to_assets", 350.0 / 1000.0),
    ):
        entry = metrics[metric]
        assert entry["status"] == "incomplete"
        assert entry["value"] is None
        assert "short_term_debt" in entry["reason"]
        assert entry["incomplete_input"] == "total_debt"
        assert entry["missing_components"] == ["short_term_debt"]
        assert entry["provisional_value"] == pytest.approx(provisional)
        row = result["financial_comparisons"]["leverage"][metric]
        assert row["status"] == "incomplete"
        assert row["values"]["AAA"] is None
        assert "short_term_debt" in row["reason"]
        assert row["differences"] == {}
    valuation = result["valuation_metrics"]["AAA"]["metrics"]
    assert valuation["enterprise_value"]["status"] == "incomplete"
    assert valuation["ev_ebitda"]["status"] == "incomplete"
    assert any(
        item["scope"] == "fundamental_metric"
        and item["field"] == "debt_to_equity"
        and item["status"] == "incomplete"
        for item in result["missing_data"]
    )


def test_normalized_payload_incomplete_flag_is_preserved(comparator):
    payload = base_payload(company_name="Alpha Test Inc.")
    debt_field = payload["statements"]["balance_sheet"]["fields"]["total_debt"]
    debt_field["incomplete"] = True
    debt_field["missing_components"] = ["short_term_debt"]
    peer = base_payload(company_name="Beta Test Inc.", revenue=1500.0)
    result = comparator.compare(
        ["AAA", "BBB"],
        financial_data={"AAA": payload, "BBB": peer},
        market_data={"snapshots": {
            "AAA": make_snapshot(price=42.0),
            "BBB": make_snapshot(ticker="BBB", price=20.0),
        }},
        mode="fundamentals",
    )
    metrics = result["financial_metrics"]["AAA"]["metrics"]
    for metric in ("debt_to_equity", "debt_to_assets"):
        assert metrics[metric]["status"] == "incomplete"
        assert "short_term_debt" in metrics[metric]["reason"]
    valuation = result["valuation_metrics"]["AAA"]["metrics"]
    assert valuation["enterprise_value"]["status"] == "incomplete"
    assert "short_term_debt" in valuation["enterprise_value"]["reason"]


def test_derived_metrics_record_input_provenance(comparator):
    alpha = base_payload(company_name="Alpha Test Inc.")
    beta = base_payload(company_name="Beta Test Inc.", revenue=1500.0)
    result = comparator.compare(
        ["AAA", "BBB"],
        financial_data={"AAA": alpha, "BBB": beta},
        market_data={
            "snapshots": {
                "AAA": make_snapshot(price=42.0),
                "BBB": make_snapshot(ticker="BBB", price=20.0),
            },
            "prices": {
                "AAA": price_rows("AAA"),
                "BBB": price_rows("BBB", closes=[20.0, 20.5, 20.1, 20.8, 20.6, 21.0, 21.2]),
            },
            "benchmarks": {"AAA": benchmark_rows()},
            "risk_free_rate": 0.04,
        },
    )
    metrics = result["financial_metrics"]["AAA"]["metrics"]
    gross = metrics["gross_margin"]
    assert gross["sources"]
    assert {source["field"] for source in gross["sources"]} >= {"revenue", "cost_of_revenue"}
    assert all(
        source["statement"] == "income_statement"
        and source["period"] == "FY2025"
        and source["raw_label"]
        and source["provenance"]
        for source in gross["sources"]
    )
    turnover_pairs = {
        (source["field"], source["period"]) for source in metrics["asset_turnover"]["sources"]
    }
    assert {("revenue", "FY2025"), ("revenue", "FY2024"), ("total_assets", "FY2025"), ("total_assets", "FY2024")} <= turnover_pairs
    growth = metrics["revenue_growth"]
    assert growth["input_fields"] == ["revenue"]
    assert {(source["field"], source["period"]) for source in growth["sources"]} == {
        ("revenue", "FY2025"), ("revenue", "FY2024"),
    }
    cash_flow = metrics["free_cash_flow"]
    assert {source["field"] for source in cash_flow["sources"]} >= {"operating_cash_flow", "capital_expenditure"}
    beta_entry = result["risk_metrics"]["AAA"]["beta"]
    assert {source["type"] for source in beta_entry["sources"]} == {"price_history", "benchmark"}
    correlation = result["risk_comparisons"]["correlations"][0]
    assert correlation["sources"]
    assert all(source["type"] == "price_history" for source in correlation["sources"])


def test_snapshot_licensing_metadata_preserved_and_unknown_stays_unknown(comparator):
    snapshot = make_snapshot(licensing={
        "source_name": "local export",
        "source_url": "https://example.invalid/data",
        "license_name": None,
    })
    peer = make_snapshot(ticker="BBB", price=20.0)
    result = comparator.compare(
        ["AAA", "BBB"],
        financial_data={
            "AAA": base_payload(company_name="Alpha Test Inc."),
            "BBB": base_payload(company_name="Beta Test Inc.", revenue=1500.0),
        },
        market_data={"snapshots": {"AAA": snapshot, "BBB": peer}},
        mode="fundamentals",
    )
    records = [
        record for record in result["licensing"]["metadata"]
        if record["scope"] == "market_snapshot"
    ]
    alpha_record = next(record for record in records if record["ticker"] == "AAA")
    beta_record = next(record for record in records if record["ticker"] == "BBB")
    assert alpha_record["status"] == "provided"
    assert alpha_record["source_name"] == "local export"
    assert alpha_record["source_url"] == "https://example.invalid/data"
    assert alpha_record["license_name"] is None
    assert alpha_record["redistribution_allowed"] is None
    assert beta_record["status"] == "unknown"
    assert beta_record["licensing_source"] == "not_provided"
    assert all(beta_record[field] is None for field in LICENSING_FIELDS)


def test_full_comparison_makes_no_network_calls(monkeypatch, comparator):
    def blocked(*args, **kwargs):
        raise AssertionError("network access attempted during offline comparison")

    for attribute in ("socket", "create_connection", "getaddrinfo"):
        if hasattr(socket, attribute):
            monkeypatch.setattr(socket, attribute, blocked)

    result = comparator.compare(
        ["AAA", "BBB"],
        financial_data={
            "AAA": base_payload(company_name="Alpha Test Inc."),
            "BBB": base_payload(company_name="Beta Test Inc.", revenue=1500.0),
        },
        market_data={
            "snapshots": {
                "AAA": make_snapshot(price=42.0),
                "BBB": make_snapshot(ticker="BBB", price=20.0),
            },
            "prices": {
                "AAA": price_rows("AAA"),
                "BBB": price_rows("BBB", closes=[20.0, 20.5, 20.1, 20.8, 20.6, 21.0, 21.2]),
            },
            "benchmarks": {"AAA": benchmark_rows()},
            "fx_rates": [fx_rate()],
            "risk_free_rate": 0.04,
        },
    )
    assert result["status"] == "ok"
    assert result["mode"] == "fundamentals_and_historical_performance"
    assert result["capabilities"]["offline_only"] is True
    assert result["capabilities"]["network_access"] is False


def test_registered_calculator_and_fsa_integration_after_audit(comparator):
    hk = base_payload(company_name="HK Issuer", currency="USD", accounting_standard="HKFRS")
    us = base_payload(company_name="US Peer")
    snapshots = {
        "0700.HK": make_snapshot(
            ticker="700.HK", company_name="HK Issuer", market="HK", price=280.0, currency="HKD",
        ),
        "AAA": make_snapshot(price=42.0),
    }
    result = comparator.compare(
        ["0700.HK", "AAA"],
        financial_data={"0700.HK": hk, "AAA": us},
        market_data={
            "snapshots": snapshots,
            "fx_rates": [fx_rate(source="synthetic test rate")],
        },
        mode="fundamentals",
        comparison_currency="USD",
    )
    metrics = result["valuation_metrics"]["0700.HK"]["metrics"]
    price_reporting = 280.0 * 0.128
    assert metrics["pe_ratio"]["calculator"] == "pe_ratio"
    assert metrics["pe_ratio"]["value"] == pytest.approx(price_reporting / 1.4)
    assert metrics["pb_ratio"]["calculator"] == "pb_ratio"
    assert metrics["ps_ratio"]["calculator"] == "ps_ratio"
    assert metrics["ev_ebitda"]["calculator"] == "ev_ebitda"
    expected = Calculator.calculate(
        "ev_ebitda",
        {"enterprise_value": 28000.0 * 0.128 + 350.0 - 300.0, "ebitda": 240.0},
    )["result"]["value"]
    assert metrics["ev_ebitda"]["value"] == pytest.approx(expected)
    assert metrics["pe_ratio"]["conversion"]["rate_source"] == "synthetic test rate"
    assert any("Financial Statement Analyzer" in item for item in result["limitations"])
