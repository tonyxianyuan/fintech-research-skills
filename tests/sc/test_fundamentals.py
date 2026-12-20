"""Fundamental comparison tests on synthetic normalized financial statements."""
from __future__ import annotations

import pytest

from sc_helpers import (
    base_payload,
    make_snapshot,
    remove_field,
    set_field,
    shift_periods,
)

from stock_comparison.models import InputValidationError


def _run(comparator, financial_data, **kwargs):
    return comparator.compare(
        kwargs.pop("companies", ["AAA", "BBB"]),
        financial_data=financial_data,
        mode="fundamentals",
        **kwargs,
    )


def test_us_vs_us_fundamental_comparison_values(comparator, payload_aaa, payload_bbb):
    result = _run(comparator, {"AAA": payload_aaa, "BBB": payload_bbb})
    assert result["mode"] == "fundamentals"
    assert result["analysis_scope"] == {
        "fundamentals": True, "valuation": True,
        "historical_performance": False, "risk": False,
    }
    profitability = result["financial_comparisons"]["profitability"]
    assert profitability["gross_margin"]["status"] == "computed"
    assert profitability["gross_margin"]["values"] == {"AAA": pytest.approx(0.40), "BBB": pytest.approx(0.40)}
    assert profitability["operating_margin"]["values"]["AAA"] == pytest.approx(0.20)
    assert profitability["operating_margin"]["values"]["BBB"] == pytest.approx(260.0 / 1500.0)
    diff = profitability["operating_margin"]["differences"]["BBB"]
    assert diff["base_company"] == "AAA"
    assert diff["absolute"] == pytest.approx(260.0 / 1500.0 - 0.20)
    assert diff["relative"] == pytest.approx((260.0 / 1500.0 - 0.20) / 0.20)

    liquidity = result["financial_comparisons"]["liquidity"]
    assert liquidity["current_ratio"]["values"]["AAA"] == pytest.approx(550.0 / 170.0)
    assert liquidity["cash_ratio"]["values"]["BBB"] == pytest.approx(420.0 / 272.0)
    leverage = result["financial_comparisons"]["leverage"]
    assert leverage["debt_to_equity"]["values"]["AAA"] == pytest.approx(350.0 / 530.0)
    assert leverage["interest_coverage"]["values"]["BBB"] == pytest.approx(13.0)
    cash_flow = result["financial_comparisons"]["cash_flow"]
    assert cash_flow["operating_cash_flow"]["values"]["AAA"] == pytest.approx(180.0)
    assert cash_flow["free_cash_flow"]["values"]["AAA"] == pytest.approx(130.0)
    assert cash_flow["cash_conversion"]["values"]["AAA"] == pytest.approx(180.0 / 140.0)
    efficiency = result["financial_comparisons"]["efficiency"]
    assert efficiency["asset_turnover"]["values"]["AAA"] == pytest.approx(1000.0 / 900.0)
    assert efficiency["inventory_turnover"]["values"]["AAA"] == pytest.approx(600.0 / 90.0)
    # Revenue growth is shared by both synthetic companies.
    growth = profitability["revenue_growth"]
    assert growth["status"] == "computed"
    assert growth["differences"]["BBB"]["absolute"] == pytest.approx(0.0)
    assert "Accounting standards differ" not in " ".join(growth["caveats"])
    # Without snapshots valuation is skipped but fundamentals remain available.
    assert result["valuation_comparisons"]["market_cap"]["status"] == "skipped"
    assert any("No market snapshot" in warning for warning in result["warnings"])


def test_hk_vs_hk_comparison(comparator):
    hk_a = base_payload(company_name="HK Alpha Ltd", currency="HKD", accounting_standard="HKFRS")
    hk_b = base_payload(
        company_name="HK Beta Ltd", currency="HKD", accounting_standard="HKFRS",
        revenue=1800.0, operating_income=300.0, net_income=210.0, eps=2.1,
        assets=1900.0, equity=950.0, debt=610.0, cash=500.0, ocf=270.0, capex=80.0, da=65.0,
    )
    result = _run(comparator, {"0700.HK": hk_a, "9988.HK": hk_b}, companies=["700.HK", "9988.HK"])
    assert result["markets"] == {"0700.HK": "HK", "9988.HK": "HK"}
    assert result["financial_comparisons"]["profitability"]["gross_margin"]["status"] == "computed"
    assert result["companies"][0]["accounting_standard"] == "HKFRS"
    assert result["companies"][0]["reporting_currency"] == "HKD"
    assert result["financial_comparisons"]["profitability"]["gross_margin"]["differences"]["9988.HK"]["absolute"] == pytest.approx(0.0)


def test_us_vs_hk_flags_accounting_differences(comparator):
    us = base_payload(company_name="US Alpha")
    hk = base_payload(company_name="HK Beta", currency="HKD", accounting_standard="HKFRS", revenue=1500.0)
    result = _run(comparator, {"AAA": us, "0700.HK": hk}, companies=["AAA", "0700.HK"])
    row = result["financial_comparisons"]["profitability"]["gross_margin"]
    assert row["status"] == "computed"
    assert row["comparison"]["accounting_comparable"] is False
    assert any("Accounting standards differ" in caveat for caveat in row["caveats"])
    assert any("Accounting standards differ" in caveat for caveat in result["valuation_comparisons"]["pe_ratio"]["caveats"])
    # Amount comparisons across currencies are not comparable without comparison_currency + FX.
    revenue = result["financial_comparisons"]["profitability"]["revenue"]
    assert revenue["values"] == {"AAA": pytest.approx(1000.0), "0700.HK": pytest.approx(1500.0)}
    assert any("Currencies differ" in caveat for caveat in revenue["caveats"])


def test_currency_amounts_compare_after_explicit_conversion(comparator):
    us = base_payload(company_name="US Alpha")
    hk = base_payload(company_name="HK Beta", currency="HKD", accounting_standard="HKFRS", revenue=1500.0)
    fx = [{"source_currency": "HKD", "target_currency": "USD", "rate": 0.128, "rate_date": "2025-12-31", "source": "test rate"}]
    result = _run(
        comparator,
        {"AAA": us, "0700.HK": hk},
        companies=["AAA", "0700.HK"],
        comparison_currency="USD",
        market_data={"fx_rates": fx},
    )
    revenue = result["financial_comparisons"]["profitability"]["revenue"]
    assert revenue["status"] == "computed"
    assert revenue["comparison_values"] == {"AAA": pytest.approx(1000.0), "0700.HK": pytest.approx(1500.0 * 0.128)}
    assert revenue["differences"]["0700.HK"]["absolute"] == pytest.approx(192.0 - 1000.0)
    conversion = revenue["conversions"]["0700.HK"]
    assert conversion["source_currency"] == "HKD"
    assert conversion["target_currency"] == "USD"
    assert conversion["rate"] == 0.128
    assert conversion["rate_date"] == "2025-12-31"
    assert conversion["rate_source"] == "test rate"
    assert conversion["direction"] == "source_to_target"


def test_missing_fx_skips_currency_comparison_without_guess(comparator):
    us = base_payload(company_name="US Alpha")
    hk = base_payload(company_name="HK Beta", currency="HKD", accounting_standard="HKFRS", revenue=1500.0)
    result = _run(
        comparator,
        {"AAA": us, "0700.HK": hk},
        companies=["AAA", "0700.HK"],
        comparison_currency="USD",
    )
    revenue = result["financial_comparisons"]["profitability"]["revenue"]
    assert revenue["status"] == "not_comparable"
    assert "Missing FX rate" in revenue["reason"]
    assert revenue["differences"] == {}
    # Ratios remain comparable across the two companies.
    margin = result["financial_comparisons"]["profitability"]["gross_margin"]
    assert margin["status"] == "computed"
    assert margin["values"]["0700.HK"] == pytest.approx(0.40)


def test_roe_basis_mismatch_is_not_comparable(comparator):
    us = base_payload(company_name="US Alpha")
    set_field(us, "income_statement", "profit_attributable_to_owners", current=140.0, prior=112.0)
    hk = base_payload(company_name="HK Beta", currency="USD", accounting_standard="HKFRS", revenue=1500.0)
    result = _run(comparator, {"AAA": us, "BBB": hk})
    roa = result["financial_comparisons"]["profitability"]["roa"]
    roe = result["financial_comparisons"]["profitability"]["roe"]
    assert roa["status"] == "computed"
    assert roa["comparison"]["basis_comparable"] is True
    assert roe["status"] == "not_comparable"
    assert roe["comparison"]["basis_comparable"] is False
    assert roe["differences"] == {}
    assert any("Accounting basis differs" in caveat for caveat in roe["caveats"])
    assert "parent_attributable" in " ".join(roe["caveats"])
    assert result["financial_metrics"]["AAA"]["metrics"]["roe"]["basis"] == "parent_attributable"
    assert result["financial_metrics"]["BBB"]["metrics"]["roe"]["basis"] == "consolidated"


def test_incompatible_reporting_periods_are_not_comparable(comparator):
    a = base_payload(company_name="Alpha Test Inc.")
    b = shift_periods(base_payload(company_name="Beta Test Inc.", revenue=1500.0), 2)
    result = _run(comparator, {"AAA": a, "BBB": b})
    assert result["reporting_periods"]["status"] == "not_aligned"
    assert result["reporting_periods"]["period"] is None
    assert result["reporting_periods"]["selected_period_by_company"] == {"AAA": "FY2025", "BBB": "FY2023"}
    row = result["financial_comparisons"]["profitability"]["gross_margin"]
    assert row["status"] == "not_comparable"
    assert row["differences"] == {}
    assert "No common reporting period" in row["reason"]
    # Values remain visible for transparency, labelled with each company's period.
    assert row["periods"] == {"AAA": "FY2025", "BBB": "FY2023"}
    assert row["values"]["AAA"] == pytest.approx(0.40)
    assert any("Reporting periods are not aligned" in warning for warning in result["warnings"])


def test_requested_period_missing_for_one_company(comparator):
    a = base_payload(company_name="Alpha Test Inc.")
    b = base_payload(company_name="Beta Test Inc.", revenue=1500.0, fiscal_year=2024)
    result = _run(comparator, {"AAA": a, "BBB": b}, period="FY2025")
    assert result["reporting_periods"]["status"] == "not_aligned"
    assert result["reporting_periods"]["period"] == "FY2025"
    assert "unavailable for: BBB" in result["reporting_periods"]["reason"]
    row = result["financial_comparisons"]["profitability"]["gross_margin"]
    assert row["status"] == "not_comparable"
    assert row["periods"] == {"AAA": "FY2025", "BBB": "FY2024"}


def test_unknown_requested_period_raises(comparator, payload_aaa, payload_bbb):
    with pytest.raises(InputValidationError) as excinfo:
        _run(comparator, {"AAA": payload_aaa, "BBB": payload_bbb}, period="FY2099")
    assert excinfo.value.code == "period_unknown"


def test_missing_financial_data_for_one_company(comparator, payload_aaa):
    result = _run(comparator, {"AAA": payload_aaa})
    assert any("No financial statement data was supplied for BBB" in warning for warning in result["warnings"])
    assert result["financial_metrics"]["BBB"]["status"] == "skipped"
    assert all(
        entry["status"] == "skipped"
        for entry in result["financial_metrics"]["BBB"]["metrics"].values()
    )
    row = result["financial_comparisons"]["profitability"]["gross_margin"]
    assert row["status"] in ("not_comparable", "incomplete")
    assert row["reason"]
    assert row["values"]["AAA"] == pytest.approx(0.40)
    assert row["values"]["BBB"] is None
    assert any(item["scope"] == "financial_statements" and item["ticker"] == "BBB" for item in result["missing_data"])


def test_negative_equity_skips_roe_and_debt_to_equity(comparator):
    a = base_payload(company_name="Alpha Test Inc.", equity=-100.0)
    b = base_payload(company_name="Beta Test Inc.", revenue=1500.0)
    result = _run(comparator, {"AAA": a, "BBB": b})
    a_metrics = result["financial_metrics"]["AAA"]["metrics"]
    assert a_metrics["roe"]["status"] == "skipped"
    assert "equity" in a_metrics["roe"]["reason"].lower()
    assert a_metrics["debt_to_equity"]["status"] == "skipped"
    assert a_metrics["gross_margin"]["status"] == "computed"
    row = result["financial_comparisons"]["profitability"]["roe"]
    assert row["status"] == "incomplete"
    assert "AAA" in row["reason"]
    assert row["values"]["BBB"] is not None
    assert row["differences"] == {}  # only one computed value remains


def test_missing_inventory_skips_quick_ratio_and_inventory_turnover(comparator, payload_aaa, payload_bbb):
    remove_field(payload_aaa, "balance_sheet", "inventory")
    result = _run(comparator, {"AAA": payload_aaa, "BBB": payload_bbb})
    metrics = result["financial_metrics"]["AAA"]["metrics"]
    assert metrics["quick_ratio"]["status"] == "skipped"
    assert "inventory" in metrics["quick_ratio"]["reason"].lower()
    assert metrics["inventory_turnover"]["status"] == "skipped"
    row = result["financial_comparisons"]["liquidity"]["quick_ratio"]
    assert row["status"] == "incomplete"
    assert row["values"]["AAA"] is None
    assert row["values"]["BBB"] is not None


def test_zero_revenue_and_negative_growth_base_are_skipped(comparator):
    zero_rev = base_payload(company_name="Zero Revenue", revenue=0.0)
    set_field(zero_rev, "income_statement", "cost_of_revenue", current=0.0, prior=0.0)
    set_field(zero_rev, "income_statement", "gross_profit", current=0.0, prior=0.0)
    other = base_payload(company_name="Normal Co", revenue=1500.0)
    result = _run(comparator, {"AAA": zero_rev, "BBB": other})
    metrics = result["financial_metrics"]["AAA"]["metrics"]
    assert metrics["gross_margin"]["status"] == "skipped"
    assert "revenue" in metrics["gross_margin"]["reason"].lower()
    assert metrics["net_margin"]["status"] == "skipped"
    growth = result["financial_comparisons"]["profitability"]["revenue_growth"]
    assert growth["status"] == "incomplete"
    assert "AAA" in growth["reason"]

    negative_base = base_payload(company_name="Loss Co", net_income=-50.0)
    result_neg = _run(comparator, {"AAA": negative_base, "BBB": other})
    cash_growth = result_neg["financial_comparisons"]["cash_flow"]["cash_flow_growth"]
    assert result_neg["financial_metrics"]["AAA"]["metrics"]["cash_conversion"]["status"] == "skipped"
    # Operating cash flow prior base is positive, so growth remains computed.
    assert cash_growth["status"] == "computed"

    negative_ocf = base_payload(company_name="Neg OCF", ocf=-20.0)
    set_field(negative_ocf, "cash_flow", "operating_cash_flow", current=-20.0, prior=-10.0)
    result_ocf = _run(comparator, {"AAA": negative_ocf, "BBB": other})
    ocf_growth = result_ocf["financial_metrics"]["AAA"]["metrics"]["cash_flow_growth"]
    assert ocf_growth["status"] == "skipped"
    assert "negative" in ocf_growth["reason"].lower()


def test_zero_base_difference_has_no_relative_percentage(comparator):
    a = base_payload(company_name="Alpha Test Inc.")
    set_field(a, "income_statement", "operating_income", current=0.0)
    b = base_payload(company_name="Beta Test Inc.", revenue=1500.0, operating_income=260.0)
    result = _run(comparator, {"AAA": a, "BBB": b})
    row = result["financial_comparisons"]["profitability"]["operating_margin"]
    assert row["status"] == "computed"
    assert row["values"]["AAA"] == pytest.approx(0.0)
    diff = row["differences"]["BBB"]
    assert diff["absolute"] == pytest.approx(260.0 / 1500.0)
    assert diff["relative"] is None
    assert "zero" in diff["relative_note"].lower()


def test_fiscal_year_end_mismatch_is_flagged_but_compared(comparator):
    a = base_payload(company_name="Dec Year End", fiscal_year_end="12-31")
    b = base_payload(company_name="Sep Year End", fiscal_year_end="09-30", revenue=1500.0)
    result = _run(comparator, {"AAA": a, "BBB": b})
    assert result["reporting_periods"]["status"] == "aligned"
    assert result["reporting_periods"]["fiscal_year_end_aligned"] is False
    row = result["financial_comparisons"]["profitability"]["gross_margin"]
    assert row["status"] == "computed"
    assert any("Fiscal year ends differ" in caveat for caveat in row["caveats"])
    assert any("Fiscal year ends differ" in warning for warning in result["warnings"])


def test_key_differences_are_factual_and_not_investment_advice(comparator, payload_aaa, payload_bbb):
    result = _run(comparator, {"AAA": payload_aaa, "BBB": payload_bbb})
    differences = result["comparison_results"]["key_differences"]
    assert differences
    assert len(differences) <= 12
    for item in differences:
        assert item["observation"]
        assert "Factual" not in item["observation"]  # observation is pure factual text
        prompt = item["interpretation"].lower()
        assert "not an investment recommendation" in prompt or "not a valuation verdict" in prompt or "not " in prompt
        assert "strong buy" not in prompt
        assert len(item["companies"]) >= 2
    summary = result["comparison_results"]["summary"]
    assert summary["fundamentals"]["total"] == 20
    assert summary["fundamentals"]["computed"] >= 15

    financial_data = result["financial_comparisons"]["profitability"]
    assert financial_data["gross_margin"]["differences"]["BBB"]["absolute"] == pytest.approx(0.0)


def test_companies_validation(comparator, payload_aaa):
    with pytest.raises(InputValidationError) as excinfo:
        comparator.compare(["AAA"], financial_data={"AAA": payload_aaa}, mode="fundamentals")
    assert excinfo.value.code == "insufficient_companies"

    with pytest.raises(InputValidationError) as missing:
        comparator.compare(["AAA", "BBB"], mode="fundamentals")
    assert missing.value.code == "missing_financial_data"

    with pytest.raises(InputValidationError) as unknown_option:
        comparator.compare(
            ["AAA", "BBB"], financial_data={"AAA": payload_aaa, "BBB": payload_aaa},
            mode="fundamentals", options={"unsupported": True},
        )
    assert unknown_option.value.code == "invalid_options"


def test_mode_fundamentals_ignores_supplied_prices_with_warning(comparator, payload_aaa, payload_bbb):
    result = comparator.compare(
        ["AAA", "BBB"],
        financial_data={"AAA": payload_aaa, "BBB": payload_bbb},
        market_data={"prices": {"AAA": [{"date": "2025-01-02", "ticker": "AAA", "close": 10.0}]}},
        mode="fundamentals",
    )
    assert result["analysis_scope"]["historical_performance"] is False
    assert any("historical performance analysis was not run" in warning for warning in result["warnings"])
    assert result["historical_performance_metrics"] == {}
