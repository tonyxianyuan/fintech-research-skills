"""Valuation tests: market cap, multiples, EV, FX handling and edge cases."""
from __future__ import annotations

import pytest

from sc_helpers import (
    base_payload,
    fx_rate,
    make_snapshot,
    remove_field,
    set_field,
    write_json_file,
)

from financial_statement_analyzer import FinancialStatementAnalyzer
from stock_comparison import StockComparator
from stock_comparison.models import InputValidationError
from stock_comparison.validator import validate_snapshot


def _run(comparator, financial_data, market_data=None, **kwargs):
    return comparator.compare(
        kwargs.pop("companies", ["AAA", "BBB"]),
        financial_data=financial_data,
        market_data=market_data,
        mode="fundamentals",
        **kwargs,
    )


def _valuation_inputs():
    a = base_payload(company_name="Alpha Test Inc.")
    b = base_payload(company_name="Beta Test Inc.", revenue=1500.0, net_income=190.0, eps=1.9)
    snapshots = {
        "AAA": make_snapshot(price=42.0, shares_outstanding=100.0, forward_eps=1.6, forward_eps_period="FY2026", forward_eps_source="synthetic forecast"),
        "BBB": make_snapshot(ticker="BBB", company_name="Beta Test Inc.", price=20.0, shares_outstanding=100.0),
    }
    return a, b, {"snapshots": snapshots}


def test_valuation_metrics_expected_values(comparator):
    a, b, market = _valuation_inputs()
    result = _run(comparator, {"AAA": a, "BBB": b}, market)
    valuation = result["valuation_metrics"]["AAA"]["metrics"]
    assert valuation["market_cap"]["value"] == pytest.approx(4200.0)
    assert valuation["market_cap"]["currency"] == "USD"
    assert valuation["eps"]["value"] == pytest.approx(1.4)
    assert valuation["eps"]["currency"] == "USD"
    assert valuation["pe_ratio"]["value"] == pytest.approx(42.0 / 1.4)
    assert valuation["forward_pe"]["value"] == pytest.approx(42.0 / 1.6)
    assert valuation["forward_pe"]["forecast_period"] == "FY2026"
    assert valuation["forward_pe"]["forecast_source"] == "synthetic forecast"
    assert valuation["earnings_yield"]["value"] == pytest.approx(1.4 / 42.0)
    assert valuation["pb_ratio"]["value"] == pytest.approx(42.0 / (530.0 / 100.0))
    assert valuation["ps_ratio"]["value"] == pytest.approx(42.0 / (1000.0 / 100.0))
    assert valuation["enterprise_value"]["value"] == pytest.approx(4200.0 + 350.0 - 300.0)
    assert valuation["enterprise_value"]["currency"] == "USD"
    assert valuation["ev_ebitda"]["value"] == pytest.approx((4200.0 + 350.0 - 300.0) / (200.0 + 40.0))
    for metric, entry in valuation.items():
        assert entry["inputs"] or entry["reason"], metric

    rows = result["valuation_comparisons"]
    assert rows["pe_ratio"]["status"] == "computed"
    assert rows["pe_ratio"]["values"]["BBB"] == pytest.approx(20.0 / 1.9)
    assert rows["market_cap"]["status"] == "computed"
    # Only AAA has a supplied forecast, so forward P/E is incomplete for the pair.
    assert rows["forward_pe"]["status"] == "incomplete"
    assert "BBB" in rows["forward_pe"]["reason"]
    assert "No explicit forward EPS forecast" in rows["forward_pe"]["reason"]
    assert rows["market_cap"]["comparison"]["accounting_comparable"] is None  # not accounting dependent
    assert result["valuation_metrics"]["AAA"]["share_class"] == "common"
    assert result["valuation_metrics"]["AAA"]["observation_date"] == "2025-12-31"


def test_hk_company_reporting_in_usd_requires_fx_for_price_mixing(comparator):
    hk = base_payload(company_name="HK Issuer", currency="USD", accounting_standard="HKFRS")
    us = base_payload(company_name="US Peer")
    snapshots = {
        "0700.HK": make_snapshot(ticker="700.HK", company_name="HK Issuer", market="HK", price=280.0, currency="HKD"),
        "AAA": make_snapshot(price=42.0),
    }
    result = _run(
        comparator,
        {"0700.HK": hk, "AAA": us},
        {"snapshots": snapshots},
        companies=["0700.HK", "AAA"],
    )
    hk_metrics = result["valuation_metrics"]["0700.HK"]["metrics"]
    assert hk_metrics["market_cap"]["status"] == "computed"
    assert hk_metrics["market_cap"]["value"] == pytest.approx(28000.0)
    assert hk_metrics["market_cap"]["currency"] == "HKD"
    assert hk_metrics["eps"]["status"] == "computed"
    for metric in ("pe_ratio", "pb_ratio", "ps_ratio", "earnings_yield", "enterprise_value"):
        assert hk_metrics[metric]["status"] == "skipped", metric
        assert "Missing FX rate" in hk_metrics[metric]["reason"]
    assert hk_metrics["ev_ebitda"]["status"] == "skipped"
    assert "Enterprise value is unavailable" in hk_metrics["ev_ebitda"]["reason"]
    # US peer remains fully computed without FX.
    assert result["valuation_metrics"]["AAA"]["metrics"]["pe_ratio"]["status"] == "computed"
    # Cross-company amount comparison is blocked without explicit conversion.
    assert result["valuation_comparisons"]["market_cap"]["status"] == "not_comparable"
    assert any(item["scope"] == "valuation_metric" and "FX rate" in item["reason"] for item in result["missing_data"])


def test_explicit_fx_rate_converts_valuation_and_records_provenance(comparator):
    hk = base_payload(company_name="HK Issuer", currency="USD", accounting_standard="HKFRS")
    us = base_payload(company_name="US Peer")
    snapshots = {
        "0700.HK": make_snapshot(ticker="700.HK", company_name="HK Issuer", market="HK", price=280.0, currency="HKD"),
        "AAA": make_snapshot(price=42.0),
    }
    market = {
        "snapshots": snapshots,
        "fx_rates": [fx_rate(source="synthetic test rate")],
    }
    result = _run(
        comparator,
        {"0700.HK": hk, "AAA": us},
        market,
        companies=["0700.HK", "AAA"],
        comparison_currency="USD",
    )
    metrics = result["valuation_metrics"]["0700.HK"]["metrics"]
    price_rep = 280.0 * 0.128
    assert metrics["pe_ratio"]["value"] == pytest.approx(price_rep / 1.4)
    assert metrics["pb_ratio"]["value"] == pytest.approx(price_rep / 5.3)
    assert metrics["ps_ratio"]["value"] == pytest.approx(price_rep / 10.0)
    assert metrics["earnings_yield"]["value"] == pytest.approx(1.4 / price_rep)
    assert metrics["enterprise_value"]["value"] == pytest.approx(28000.0 * 0.128 + 350.0 - 300.0)
    assert metrics["enterprise_value"]["currency"] == "USD"
    assert metrics["ev_ebitda"]["value"] == pytest.approx((28000.0 * 0.128 + 50.0) / 240.0)

    conversion = metrics["pe_ratio"]["conversion"]
    assert conversion["source_currency"] == "HKD"
    assert conversion["target_currency"] == "USD"
    assert conversion["rate"] == 0.128
    assert conversion["rate_date"] == "2025-12-31"
    assert conversion["rate_source"] == "synthetic test rate"
    assert conversion["direction"] == "source_to_target"
    assert conversion["direction_label"] == "1 HKD = 0.128 USD"

    ev_conversion = metrics["enterprise_value"]["conversion"]
    assert ev_conversion["source_currency"] == "HKD"
    assert ev_conversion["target_currency"] == "USD"

    # Comparison converts market cap to USD and records row-level conversions.
    row = result["valuation_comparisons"]["market_cap"]
    assert row["status"] == "computed"
    assert row["values"] == {"0700.HK": pytest.approx(28000.0), "AAA": pytest.approx(4200.0)}
    assert row["comparison_values"] == {"0700.HK": pytest.approx(3584.0), "AAA": pytest.approx(4200.0)}
    assert row["comparison_currency"] == "USD"
    assert row["conversions"]["0700.HK"]["rate"] == 0.128
    assert row["differences"]["AAA"]["absolute"] == pytest.approx(4200.0 - 3584.0)
    # EPS is already reported in USD, so no EPS conversion is required; market cap uses HKD.
    eps_row = result["valuation_comparisons"]["eps"]
    assert eps_row["status"] == "computed"
    assert eps_row["comparison_values"]["0700.HK"] == pytest.approx(1.4)
    assert eps_row["currencies"] == {"0700.HK": "USD", "AAA": "USD"}
    assert eps_row["conversions"] == {}


def test_snapshot_level_exchange_rate_is_used_and_validated(comparator):
    hk = base_payload(company_name="HK Issuer", currency="USD", accounting_standard="HKFRS")
    us = base_payload(company_name="US Peer")
    snap = make_snapshot(
        ticker="0700.HK", market="HK", price=280.0, currency="HKD",
        exchange_rate=0.128, exchange_rate_to="USD",
        exchange_rate_date="2025-12-31", exchange_rate_source="snapshot rate",
    )
    result = _run(
        comparator,
        {"0700.HK": hk, "AAA": us},
        {"snapshots": {"0700.HK": snap, "AAA": make_snapshot(price=42.0)}},
        companies=["0700.HK", "AAA"],
    )
    assert result["valuation_metrics"]["0700.HK"]["metrics"]["pe_ratio"]["value"] == pytest.approx((280.0 * 0.128) / 1.4)
    fx_records = result["data_sources"]["fx_rates"]
    assert any(record["source_currency"] == "HKD" and record["target_currency"] == "USD" and record["source"] == "snapshot rate" for record in fx_records)

    incomplete = make_snapshot(
        ticker="0700.HK", market="HK", price=280.0, currency="HKD",
        exchange_rate=0.128, exchange_rate_to="USD", exchange_rate_date=None,
    )
    result_incomplete = _run(
        comparator,
        {"0700.HK": hk, "AAA": us},
        {"snapshots": {"0700.HK": incomplete, "AAA": make_snapshot(price=42.0)}},
        companies=["0700.HK", "AAA"],
    )
    assert result_incomplete["valuation_metrics"]["0700.HK"]["metrics"]["pe_ratio"]["status"] == "skipped"
    assert any(item["code"] == "incomplete_snapshot_fx_rate" for item in result_incomplete["validation"]["issues"])


def test_hk_company_reporting_in_hkd_needs_no_fx(comparator):
    hk_a = base_payload(company_name="HK Alpha", currency="HKD", accounting_standard="HKFRS", eps=3.2)
    hk_b = base_payload(company_name="HK Beta", currency="HKD", accounting_standard="HKFRS", revenue=1500.0, eps=3.8)
    snapshots = [
        make_snapshot(ticker="0700.HK", company_name="HK Alpha", market="HK", price=280.0, currency="HKD", shares_outstanding=100.0),
        make_snapshot(ticker="9988.HK", company_name="HK Beta", market="HK", price=190.0, currency="HKD", shares_outstanding=100.0),
    ]
    result = _run(
        comparator,
        {"0700.HK": hk_a, "9988.HK": hk_b},
        {"snapshots": snapshots},
        companies=["0700.HK", "9988.HK"],
    )
    metrics = result["valuation_metrics"]["0700.HK"]["metrics"]
    assert metrics["pe_ratio"]["value"] == pytest.approx(280.0 / 3.2)
    assert metrics["pe_ratio"]["conversion"] is None
    assert metrics["enterprise_value"]["value"] == pytest.approx(28000.0 + 350.0 - 300.0)
    assert result["valuation_comparisons"]["pe_ratio"]["status"] == "computed"


def test_incomplete_or_partial_debt_blocks_enterprise_value(comparator, payload_bbb):
    missing_debt = base_payload(company_name="Alpha Test Inc.")
    remove_field(missing_debt, "balance_sheet", "total_debt")
    result = _run(
        comparator,
        {"AAA": missing_debt, "BBB": payload_bbb},
        {"snapshots": {"AAA": make_snapshot(price=42.0), "BBB": make_snapshot(ticker="BBB", price=20.0)}},
    )
    ev = result["valuation_metrics"]["AAA"]["metrics"]["enterprise_value"]
    assert ev["status"] == "incomplete"
    assert "Total debt is unavailable" in ev["reason"]
    assert result["valuation_metrics"]["AAA"]["metrics"]["ev_ebitda"]["status"] == "incomplete"
    assert result["valuation_comparisons"]["enterprise_value"]["status"] == "incomplete"

    missing_cash = base_payload(company_name="Alpha Test Inc.")
    remove_field(missing_cash, "balance_sheet", "cash_and_cash_equivalents")
    result_cash = _run(
        comparator,
        {"AAA": missing_cash, "BBB": payload_bbb},
        {"snapshots": {"AAA": make_snapshot(price=42.0), "BBB": make_snapshot(ticker="BBB", price=20.0)}},
    )
    ev_cash = result_cash["valuation_metrics"]["AAA"]["metrics"]["enterprise_value"]
    assert ev_cash["status"] == "incomplete"
    assert "Cash and cash equivalents is unavailable" in ev_cash["reason"]


def test_partial_debt_flag_from_completed_analysis_blocks_enterprise_value(tmp_path, comparator):
    analyzer = FinancialStatementAnalyzer()
    path = write_json_file(tmp_path, "alpha.json", base_payload(company_name="Alpha Test Inc."))
    analysis = analyzer.analyze(path)
    debt_field = analysis["statements"]["balance_sheet"]["fields"]["total_debt"]
    debt_field["incomplete"] = True
    debt_field["missing_components"] = ["short_term_debt"]
    result = _run(
        comparator,
        {"AAA": analysis, "BBB": base_payload(company_name="Beta Test Inc.", revenue=1500.0)},
        {"snapshots": {"AAA": make_snapshot(price=42.0), "BBB": make_snapshot(ticker="BBB", price=20.0)}},
    )
    ev = result["valuation_metrics"]["AAA"]["metrics"]["enterprise_value"]
    assert ev["status"] == "incomplete"
    assert "incomplete" in ev["reason"].lower()
    assert "short_term_debt" in ev["reason"]


def test_negative_earnings_equity_and_forward_eps(comparator):
    loss_maker = base_payload(company_name="Loss Maker", net_income=-50.0, eps=-0.5, equity=-100.0)
    peer = base_payload(company_name="Peer Co", revenue=1500.0)
    snapshots = {
        "AAA": make_snapshot(price=10.0, forward_eps=-0.2),
        "BBB": make_snapshot(ticker="BBB", price=20.0, forward_eps=1.5),
    }
    result = _run(comparator, {"AAA": loss_maker, "BBB": peer}, {"snapshots": snapshots})
    metrics = result["valuation_metrics"]["AAA"]["metrics"]
    assert metrics["pe_ratio"]["status"] == "skipped"
    assert "non-positive EPS" in metrics["pe_ratio"]["reason"]
    assert metrics["forward_pe"]["status"] == "skipped"
    assert "non-positive forward EPS" in metrics["forward_pe"]["reason"]
    assert metrics["earnings_yield"]["status"] == "computed"
    assert metrics["earnings_yield"]["value"] == pytest.approx(-0.5 / 10.0)
    assert metrics["pb_ratio"]["status"] == "skipped"
    assert "non-positive book equity" in metrics["pb_ratio"]["reason"]
    assert metrics["market_cap"]["value"] == pytest.approx(1000.0)
    # P/E is still computed for the profitable peer, so the comparison row is incomplete.
    row = result["valuation_comparisons"]["pe_ratio"]
    assert row["status"] == "incomplete"
    assert "AAA" in row["reason"]
    assert row["differences"] == {}


def test_zero_or_missing_denominators_skip_safely(comparator):
    zero_revenue = base_payload(company_name="No Revenue", revenue=0.0)
    set_field(zero_revenue, "income_statement", "cost_of_revenue", current=0.0, prior=0.0)
    set_field(zero_revenue, "income_statement", "gross_profit", current=0.0, prior=0.0)
    zero_equity = base_payload(company_name="No Equity", equity=0.0)
    peer = base_payload(company_name="Peer Co", revenue=1500.0)
    snapshots = {
        "AAA": make_snapshot(ticker="AAA", price=10.0),
        "BBB": make_snapshot(ticker="BBB", price=20.0),
    }
    result = _run(comparator, {"AAA": zero_revenue, "BBB": peer}, {"snapshots": snapshots})
    metrics = result["valuation_metrics"]["AAA"]["metrics"]
    assert metrics["ps_ratio"]["status"] == "skipped"
    assert "non-positive revenue" in metrics["ps_ratio"]["reason"]

    result_eq = _run(comparator, {"AAA": zero_equity, "BBB": peer}, {"snapshots": snapshots})
    eq_metrics = result_eq["valuation_metrics"]["AAA"]["metrics"]
    assert eq_metrics["pb_ratio"]["status"] == "skipped"
    assert "non-positive book equity" in eq_metrics["pb_ratio"]["reason"]


def test_missing_shares_outstanding_skips_share_count_metrics_only(comparator, payload_bbb):
    snapshot = make_snapshot(price=42.0)
    snapshot.pop("shares_outstanding")
    result = _run(
        comparator,
        {"AAA": base_payload(company_name="Alpha Test Inc."), "BBB": payload_bbb},
        {"snapshots": {"AAA": snapshot, "BBB": make_snapshot(ticker="BBB", price=20.0)}},
    )
    metrics = result["valuation_metrics"]["AAA"]["metrics"]
    assert metrics["pe_ratio"]["status"] == "computed"
    for name in ("market_cap", "pb_ratio", "ps_ratio", "enterprise_value", "ev_ebitda"):
        assert metrics[name]["status"] == "skipped", name
        assert "Shares outstanding" in metrics[name]["reason"] or "Market capitalization" in metrics[name]["reason"]
    assert any(item["code"] == "missing_shares_outstanding" for item in result["validation"]["issues"])
    assert any(item["scope"] == "market_snapshot" and item["field"] == "shares_outstanding" for item in result["missing_data"])


def test_missing_ebitda_inputs_and_negative_ebitda(comparator, payload_bbb):
    no_da = base_payload(company_name="Alpha Test Inc.")
    remove_field(no_da, "cash_flow", "depreciation_and_amortization")
    result = _run(
        comparator,
        {"AAA": no_da, "BBB": payload_bbb},
        {"snapshots": {"AAA": make_snapshot(price=42.0), "BBB": make_snapshot(ticker="BBB", price=20.0)}},
    )
    metrics = result["valuation_metrics"]["AAA"]["metrics"]
    assert metrics["enterprise_value"]["status"] == "computed"
    assert metrics["ev_ebitda"]["status"] == "skipped"
    assert "depreciation_and_amortization" in metrics["ev_ebitda"]["reason"]

    negative_ebitda = base_payload(company_name="Alpha Test Inc.", operating_income=-100.0, interest_expense=5.0)
    result_neg = _run(
        comparator,
        {"AAA": negative_ebitda, "BBB": payload_bbb},
        {"snapshots": {"AAA": make_snapshot(price=42.0), "BBB": make_snapshot(ticker="BBB", price=20.0)}},
    )
    assert result_neg["valuation_metrics"]["AAA"]["metrics"]["ev_ebitda"]["status"] == "skipped"
    assert "non-positive EBITDA" in result_neg["valuation_metrics"]["AAA"]["metrics"]["ev_ebitda"]["reason"]


def test_missing_snapshot_skips_valuation_but_keeps_fundamentals(comparator, payload_aaa, payload_bbb):
    result = _run(comparator, {"AAA": payload_aaa, "BBB": payload_bbb})
    assert result["valuation_metrics"]["AAA"]["status"] == "skipped"
    assert all(entry["status"] == "skipped" for entry in result["valuation_metrics"]["AAA"]["metrics"].values())
    assert any("No market snapshot was supplied for AAA" in warning for warning in result["warnings"])
    assert any(item["scope"] == "market_snapshot" and item["ticker"] == "AAA" for item in result["missing_data"])
    assert result["financial_comparisons"]["profitability"]["gross_margin"]["status"] == "computed"


def test_invalid_snapshots_mark_valuation_invalid_input(comparator, payload_aaa, payload_bbb):
    bad_price = make_snapshot(price=0.0)
    result = _run(
        comparator,
        {"AAA": payload_aaa, "BBB": payload_bbb},
        {"snapshots": {"AAA": bad_price, "BBB": make_snapshot(ticker="BBB", price=20.0)}},
    )
    assert result["valuation_metrics"]["AAA"]["status"] == "invalid_input"
    assert all(entry["status"] == "invalid_input" for entry in result["valuation_metrics"]["AAA"]["metrics"].values())
    assert result["validation"]["summary"]["error"] >= 1
    assert any(item["code"] == "non_positive_price" for item in result["validation"]["issues"])

    missing_currency = make_snapshot(currency=None)
    result_currency = _run(
        comparator,
        {"AAA": payload_aaa, "BBB": payload_bbb},
        {"snapshots": {"AAA": missing_currency, "BBB": make_snapshot(ticker="BBB", price=20.0)}},
    )
    assert result_currency["valuation_metrics"]["AAA"]["status"] == "invalid_input"
    assert any(item["code"] == "missing_currency" for item in result_currency["validation"]["issues"])


def test_validate_snapshot_ticker_consistency_and_recommended_fields():
    spec = {"ticker": "AAA", "market": "US", "original_ticker": "AAA"}
    mismatch = validate_snapshot(make_snapshot(ticker="BBB"), spec)
    assert mismatch["valid"] is False
    assert any(item["code"] == "ticker_mismatch" for item in mismatch["issues"])

    raw = make_snapshot()
    for field in ("company_name", "share_class", "data_timestamp", "source"):
        raw.pop(field)
    validation = validate_snapshot(raw, spec)
    assert validation["valid"] is True
    codes = {item["code"] for item in validation["issues"]}
    assert "missing_snapshot_field" in codes
    assert "missing_source" in codes
    assert validation["snapshot"]["source"] == "unknown"


def test_duplicate_snapshots_rejected(comparator, payload_aaa, payload_bbb):
    with pytest.raises(InputValidationError) as excinfo:
        _run(
            comparator,
            {"AAA": payload_aaa, "BBB": payload_bbb},
            {"snapshots": [make_snapshot(), make_snapshot(price=43.0)]},
        )
    assert excinfo.value.code == "duplicate_snapshot"


def test_market_cap_cross_check_and_observation_date_caveat(comparator, payload_aaa, payload_bbb):
    snapshots = {
        "AAA": make_snapshot(price=42.0, market_cap=5000.0),
        "BBB": make_snapshot(ticker="BBB", price=20.0, observation_date="2025-12-30"),
    }
    result = _run(comparator, {"AAA": payload_aaa, "BBB": payload_bbb}, {"snapshots": snapshots})
    market_cap = result["valuation_metrics"]["AAA"]["metrics"]["market_cap"]
    assert market_cap["value"] == pytest.approx(4200.0)
    assert market_cap["reported_market_cap"] == 5000.0
    assert any(item["code"] == "market_cap_mismatch" for item in result["validation"]["issues"])
    row = result["valuation_comparisons"]["pe_ratio"]
    assert any("observation dates differ" in caveat for caveat in row["caveats"])
    assert not any("observation dates differ" in caveat for caveat in result["valuation_comparisons"]["market_cap"]["caveats"])


def test_share_class_is_preserved(comparator, payload_aaa, payload_bbb):
    snapshots = {
        "AAA": make_snapshot(share_class="Class A"),
        "BBB": make_snapshot(ticker="BBB", price=20.0, share_class="Class B"),
    }
    result = _run(comparator, {"AAA": payload_aaa, "BBB": payload_bbb}, {"snapshots": snapshots})
    assert result["companies"][0]["share_class"] == "Class A"
    assert result["companies"][1]["share_class"] == "Class B"
    assert result["valuation_metrics"]["AAA"]["share_class"] == "Class A"
    assert result["valuation_metrics"]["AAA"]["metrics"]["market_cap"]["share_class"] == "Class A"
