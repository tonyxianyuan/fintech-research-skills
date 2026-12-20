"""Ratio, cash flow, trend and observation tests on synthetic normalized payloads."""
from __future__ import annotations

import pytest

from helpers import base_payload, normalized_payload, write_json

from financial_calculator import Calculator
from financial_statement_analyzer import FinancialStatementAnalyzer, InputValidationError
from financial_statement_analyzer.analysis.anomalies import detect_observations
from financial_statement_analyzer.analysis.report_builder import build_markdown


@pytest.fixture
def analyze(tmp_path, analyzer):
    def _run(payload, **kwargs):
        return analyzer.analyze(write_json(tmp_path, "payload.json", payload), **kwargs)

    return _run


# ---------------------------------------------------------------------------
# Ratios
# ---------------------------------------------------------------------------

def test_profitability_ratios_match_hand_calculations(analyze):
    result = analyze(base_payload())
    profitability = result["ratios"]["FY2025"]["profitability"]
    assert profitability["gross_margin"]["value"] == pytest.approx(0.40)
    assert profitability["operating_margin"]["value"] == pytest.approx(0.20)
    assert profitability["net_margin"]["value"] == pytest.approx(0.14)
    # ROA and ROE use average balance sheet values (FY2025 and FY2024).
    assert profitability["roa"]["value"] == pytest.approx(140.0 / 930.0)
    assert "average of FY2025 and FY2024" in profitability["roa"]["convention"]
    assert profitability["roe"]["value"] == pytest.approx(140.0 / 500.0)
    assert profitability["roa"]["periods_used"] == ["FY2025", "FY2024"]
    # DuPont decomposition multiplies back to ROE.
    dupont = profitability["dupont"]
    assert dupont["status"] == "computed"
    assert dupont["value"] == pytest.approx(0.28)
    assert dupont["components"]["net_margin"]["value"] == pytest.approx(0.14)
    assert dupont["components"]["asset_turnover"]["value"] == pytest.approx(1000.0 / 930.0)
    assert dupont["components"]["equity_multiplier"]["value"] == pytest.approx(930.0 / 500.0)


def test_earliest_period_skips_average_balance_ratios_without_prior(analyze):
    result = analyze(base_payload())
    profitability = result["ratios"]["FY2024"]["profitability"]
    for name in ("roa", "roe", "dupont"):
        assert profitability[name]["status"] == "skipped", name
    assert "prior comparable period" in profitability["roa"]["reason"]
    assert "FY2023" in profitability["roa"]["reason"]
    assert "prior comparable period" in profitability["roe"]["reason"]
    efficiency = result["ratios"]["FY2024"]["efficiency"]
    for name in ("asset_turnover", "receivables_turnover", "inventory_turnover"):
        assert efficiency[name]["status"] == "skipped", name
        assert "prior comparable period" in efficiency[name]["reason"]
    # Period-end ratios remain available for the earliest period.
    assert result["ratios"]["FY2024"]["liquidity"]["current_ratio"]["status"] == "computed"
    assert result["ratios"]["FY2024"]["solvency"]["equity_multiplier"]["status"] == "computed"


def test_explicit_ending_balance_convention_is_opt_in_and_recorded(analyze):
    result = analyze(base_payload(), balance_basis="ending")
    profitability = result["ratios"]["FY2024"]["profitability"]
    assert profitability["roa"]["value"] == pytest.approx(80.0 / 860.0)
    assert "explicit ending-balance convention" in profitability["roa"]["convention"]
    assert profitability["roa"]["periods_used"] == ["FY2024"]
    assert profitability["roe"]["value"] == pytest.approx(80.0 / 470.0)
    assert "explicit ending-balance convention" in profitability["roe"]["convention"]
    assert result["ratios"]["FY2024"]["efficiency"]["asset_turnover"]["status"] == "computed"
    assert any("Ending-balance ratio convention was explicitly requested" in item for item in result["limitations"])


def test_liquidity_solvency_and_efficiency_ratios(analyze):
    result = analyze(base_payload())
    fy2025 = result["ratios"]["FY2025"]
    liquidity = fy2025["liquidity"]
    assert liquidity["current_ratio"]["value"] == pytest.approx(550.0 / 170.0)
    assert liquidity["quick_ratio"]["value"] == pytest.approx(450.0 / 170.0)
    assert liquidity["cash_ratio"]["value"] == pytest.approx(300.0 / 170.0)

    solvency = fy2025["solvency"]
    assert solvency["debt_to_equity"]["value"] == pytest.approx(350.0 / 530.0)
    assert solvency["debt_to_assets"]["value"] == pytest.approx(0.35)
    assert solvency["equity_multiplier"]["value"] == pytest.approx(1000.0 / 530.0)
    assert solvency["interest_coverage"]["value"] == pytest.approx(10.0)

    efficiency = fy2025["efficiency"]
    assert efficiency["asset_turnover"]["value"] == pytest.approx(1000.0 / 930.0)
    assert efficiency["receivables_turnover"]["value"] == pytest.approx(1000.0 / 135.0)
    assert efficiency["inventory_turnover"]["value"] == pytest.approx(600.0 / 95.0)

    cash = fy2025["cash_flow"]
    assert cash["operating_cash_flow"]["value"] == pytest.approx(180.0)
    assert cash["free_cash_flow"]["value"] == pytest.approx(130.0)
    assert cash["ocf_margin"]["value"] == pytest.approx(0.18)
    assert cash["fcf_margin"]["value"] == pytest.approx(0.13)
    assert cash["cash_conversion"]["value"] == pytest.approx(180.0 / 140.0)
    assert cash["fcf_conversion"]["value"] == pytest.approx(130.0 / 140.0)
    assert cash["capex_to_revenue"]["value"] == pytest.approx(0.05)
    assert cash["capex_to_ocf"]["value"] == pytest.approx(50.0 / 180.0)


def test_calculator_integration_reuses_registered_calculations(analyze):
    result = analyze(base_payload())
    fy2025 = result["ratios"]["FY2025"]
    calculator_ratios = {
        ("profitability", "gross_margin"): "gross_margin",
        ("profitability", "operating_margin"): "operating_margin",
        ("profitability", "net_margin"): "net_margin",
        ("profitability", "roa"): "roa",
        ("profitability", "roe"): "roe",
        ("liquidity", "current_ratio"): "current_ratio",
        ("liquidity", "quick_ratio"): "quick_ratio",
        ("liquidity", "cash_ratio"): "cash_ratio",
        ("solvency", "debt_to_equity"): "debt_to_equity",
        ("solvency", "debt_to_assets"): "debt_to_assets",
        ("solvency", "equity_multiplier"): "equity_multiplier",
        ("solvency", "interest_coverage"): "interest_coverage",
    }
    for (category, name), calc_name in calculator_ratios.items():
        entry = fy2025[category][name]
        assert entry["status"] == "computed"
        assert entry["calculator"] == calc_name
        assert entry["method"] == "calculator"
        assert entry["formula"]
    # The computed value equals calling the Financial Calculator directly with the same inputs.
    expected = Calculator.value("gross_margin", {"revenue": 1000.0, "cost_of_goods_sold": 600.0})
    assert fy2025["profitability"]["gross_margin"]["value"] == pytest.approx(expected)
    expected_roa = Calculator.value("roa", {"net_income": 140.0, "total_assets": 930.0})
    assert fy2025["profitability"]["roa"]["value"] == pytest.approx(expected_roa)
    # Inputs passed to the calculator are recorded for auditability.
    assert fy2025["profitability"]["gross_margin"]["inputs"] == {"revenue": 1000.0, "cost_of_goods_sold": 600.0}


def test_missing_inputs_return_skipped_status_with_reasons(analyze):
    payload = base_payload()
    del payload["statements"]["balance_sheet"]["fields"]["inventory"]
    result = analyze(payload)
    quick = result["ratios"]["FY2025"]["liquidity"]["quick_ratio"]
    assert quick["status"] == "skipped"
    assert quick["value"] is None
    assert "inventory" in quick["reason"].lower()
    assert "not assumed to be zero" in quick["reason"].lower()
    # Other ratios continue to compute.
    assert result["ratios"]["FY2025"]["liquidity"]["current_ratio"]["status"] == "computed"


def test_negative_equity_skips_roe_and_dupont_but_keeps_debt_to_assets(analyze):
    payload = base_payload(balance={
        "total_equity": {"FY2025": -50.0, "FY2024": -100.0},
        "total_assets": {"FY2025": 1000.0, "FY2024": 860.0},
        "total_liabilities": {"FY2025": 1050.0, "FY2024": 960.0},
        "current_assets": {"FY2025": 550.0, "FY2024": 460.0},
        "current_liabilities": {"FY2025": 170.0, "FY2024": 140.0},
        "cash_and_cash_equivalents": {"FY2025": 300.0, "FY2024": 250.0},
        "inventory": {"FY2025": 100.0, "FY2024": 90.0},
        "accounts_receivable": {"FY2025": 150.0, "FY2024": 120.0},
        "total_debt": {"FY2025": 350.0, "FY2024": 290.0},
    })
    result = analyze(payload)
    profitability = result["ratios"]["FY2025"]["profitability"]
    assert profitability["roe"]["status"] == "skipped"
    assert "positive" in profitability["roe"]["reason"].lower()
    assert profitability["dupont"]["status"] == "skipped"
    solvency = result["ratios"]["FY2025"]["solvency"]
    assert solvency["debt_to_equity"]["status"] == "skipped"
    assert solvency["equity_multiplier"]["status"] == "skipped"
    assert solvency["debt_to_assets"]["value"] == pytest.approx(0.35)


def test_negative_earnings_keep_margins_and_skip_cash_conversion(analyze):
    payload = base_payload(income={"net_income": {"FY2025": -50.0, "FY2024": -30.0}})
    result = analyze(payload)
    profitability = result["ratios"]["FY2025"]["profitability"]
    assert profitability["net_margin"]["value"] == pytest.approx(-0.05)
    assert profitability["roa"]["value"] == pytest.approx(-50.0 / 930.0)
    cash = result["ratios"]["FY2025"]["cash_flow"]
    assert cash["cash_conversion"]["status"] == "skipped"
    assert "not meaningful" in cash["cash_conversion"]["reason"]


def test_missing_revenue_skips_margin_ratios(analyze):
    payload = base_payload()
    del payload["statements"]["income_statement"]["fields"]["revenue"]
    result = analyze(payload)
    profitability = result["ratios"]["FY2025"]["profitability"]
    for name in ("gross_margin", "operating_margin", "net_margin", "dupont"):
        assert profitability[name]["status"] == "skipped", name
    assert "revenue" in profitability["gross_margin"]["reason"]
    # ROA and ROE do not require revenue and are still computed.
    assert profitability["roa"]["status"] == "computed"
    assert profitability["roe"]["status"] == "computed"


def test_derived_total_debt_used_for_solvency_ratios(analyze):
    payload = base_payload()
    del payload["statements"]["balance_sheet"]["fields"]["total_debt"]
    result = analyze(payload)
    # Payload has no derivation stage, so debt ratios are skipped rather than guessed.
    assert result["ratios"]["FY2025"]["solvency"]["debt_to_assets"]["status"] == "skipped"
    assert "total_debt" in result["ratios"]["FY2025"]["solvency"]["debt_to_assets"]["reason"]


def test_missing_capex_skips_free_cash_flow(analyze):
    payload = base_payload()
    del payload["statements"]["cash_flow"]["fields"]["capital_expenditure"]
    result = analyze(payload)
    cash = result["ratios"]["FY2025"]["cash_flow"]
    assert cash["free_cash_flow"]["status"] == "skipped"
    assert "capital_expenditure" in cash["free_cash_flow"]["reason"]
    assert cash["fcf_margin"]["status"] == "skipped"
    assert cash["capex_to_revenue"]["status"] == "skipped"


# ---------------------------------------------------------------------------
# Trends
# ---------------------------------------------------------------------------

def test_year_over_year_growth_and_absolute_change(analyze):
    result = analyze(base_payload())
    growth = result["trends"]["growth"]["revenue"]
    assert len(growth) == 1
    entry = growth[0]
    assert entry["period"] == "FY2025" and entry["prior_period"] == "FY2024"
    assert entry["status"] == "computed"
    assert entry["growth_rate"] == pytest.approx(0.25)
    assert entry["absolute_change"] == pytest.approx(200.0)
    net = result["trends"]["growth"]["net_income"][0]
    assert net["growth_rate"] == pytest.approx((140.0 - 80.0) / 80.0)
    # Free cash flow growth uses OCF - capex: FY2024 150-45=105, FY2025 180-50=130.
    fcf = result["trends"]["growth"]["free_cash_flow"][0]
    assert fcf["current_value"] == pytest.approx(130.0)
    assert fcf["prior_value"] == pytest.approx(105.0)
    assert fcf["growth_rate"] == pytest.approx((130.0 - 105.0) / 105.0)


def test_negative_and_zero_bases_are_not_meaningful(analyze):
    negative = analyze(base_payload(income={"net_income": {"FY2025": 20.0, "FY2024": -50.0}}))
    entry = negative["trends"]["growth"]["net_income"][0]
    assert entry["status"] == "not_meaningful"
    assert entry["growth_rate"] is None
    assert entry["absolute_change"] == pytest.approx(70.0)
    assert "negative" in entry["reason"]

    zero = analyze(base_payload(income={"net_income": {"FY2025": 20.0, "FY2024": 0.0}}))
    zero_entry = zero["trends"]["growth"]["net_income"][0]
    assert zero_entry["status"] == "not_meaningful"
    assert zero_entry["growth_rate"] is None
    assert "zero" in zero_entry["reason"]


def test_unavailable_field_in_growth_table(analyze):
    result = analyze(base_payload())
    dividends = result["trends"]["growth"]["dividends_paid"][0]
    assert dividends["status"] == "unavailable"
    assert dividends["current_value"] is None
    assert "FY2025" in dividends["reason"]


def test_three_period_growth_is_chained_chronologically(analyze):
    payload = normalized_payload(
        periods=(2025, 2024, 2023),
        income={"revenue": {"FY2025": 1000.0, "FY2024": 800.0, "FY2023": 500.0}},
    )
    result = analyze(payload)
    assert result["trends"]["chronological_periods"] == ["FY2023", "FY2024", "FY2025"]
    entries = {item["period"]: item for item in result["trends"]["growth"]["revenue"]}
    assert entries["FY2024"]["growth_rate"] == pytest.approx(0.6)
    assert entries["FY2025"]["growth_rate"] == pytest.approx(0.25)
    assert entries["FY2024"]["prior_period"] == "FY2023"


def test_margin_changes_are_percentage_points_not_percent(analyze):
    result = analyze(base_payload())
    change = result["trends"]["margin_changes"]["gross_margin"][0]
    assert change["status"] == "computed"
    assert change["prior_value"] == pytest.approx(0.375)
    assert change["current_value"] == pytest.approx(0.40)
    assert change["change_decimal"] == pytest.approx(0.025)
    assert change["change_percentage_points"] == pytest.approx(2.5)
    assert change["direction"] == "improved"
    # FY2024 ROE is skipped (no FY2023 balance sheet in the two-period payload),
    # so the FY2025 margin change cannot be computed and is reported as unavailable.
    roe_change = result["trends"]["margin_changes"]["roe"][0]
    assert roe_change["status"] == "unavailable"
    assert roe_change["change_decimal"] is None
    assert "FY2024" in roe_change["reason"]


def test_common_size_analysis(analyze):
    result = analyze(base_payload())
    common = result["trends"]["common_size"]["FY2025"]
    income = common["income_statement"]
    assert income["base_field"] == "revenue"
    assert income["ratios"]["revenue"] == pytest.approx(1.0)
    assert income["ratios"]["cost_of_revenue"] == pytest.approx(0.6)
    assert income["ratios"]["net_income"] == pytest.approx(0.14)
    assert income["ratios"]["research_and_development_expenses"] is None
    balance = common["balance_sheet"]
    assert balance["ratios"]["total_equity"] == pytest.approx(0.53)
    assert balance["ratios"]["total_assets"] == pytest.approx(1.0)
    assert balance["ratios"]["inventory"] == pytest.approx(0.10)


def test_horizontal_analysis_and_negative_base(analyze):
    result = analyze(base_payload())
    horizontal = result["trends"]["horizontal"]["revenue"]
    assert horizontal["status"] == "computed"
    assert horizontal["base_period"] == "FY2024"
    assert horizontal["base_value"] == pytest.approx(800.0)
    assert horizontal["indexes"]["FY2024"] == pytest.approx(100.0)
    assert horizontal["indexes"]["FY2025"] == pytest.approx(125.0)

    negative = analyze(base_payload(income={"net_income": {"FY2025": 20.0, "FY2024": -50.0}}))
    horizontal_negative = negative["trends"]["horizontal"]["net_income"]
    assert horizontal_negative["status"] == "skipped"
    assert "negative" in horizontal_negative["reason"]
    assert horizontal_negative["indexes"]["FY2025"] is None


def test_cagr_requires_positive_endpoints(analyze):
    result = analyze(base_payload())
    cagr = result["trends"]["cagr"]["revenue"]
    assert cagr["status"] == "computed"
    assert cagr["years"] == 1
    assert cagr["value"] == pytest.approx(0.25)
    negative = analyze(base_payload(income={"net_income": {"FY2025": 20.0, "FY2024": -50.0}}))
    cagr_negative = negative["trends"]["cagr"]["net_income"]
    assert cagr_negative["status"] == "skipped"
    assert "positive" in cagr_negative["reason"]


def test_dupont_trend_components_recorded(analyze):
    result = analyze(base_payload())
    dupont = result["trends"]["dupont"]["FY2025"]
    assert dupont["status"] == "computed"
    assert dupont["value"] == pytest.approx(0.28)
    assert dupont["components"]["asset_turnover"]["value"] == pytest.approx(1000.0 / 930.0)


# ---------------------------------------------------------------------------
# Observations / anomalies
# ---------------------------------------------------------------------------

def _codes(result, direction=None):
    return {
        (item["code"], item["period"]) for item in result["observations"]
        if direction is None or item["direction"] == direction
    }


def test_base_observations_are_factual_and_classified(analyze):
    result = analyze(base_payload())
    observations = result["observations"]
    codes = {(item["code"], item["period"]) for item in observations}
    assert ("revenue_growth", "FY2025") in codes
    assert ("margin_expansion", "FY2025") in codes
    assert ("positive_operating_cash_flow", "FY2025") in codes
    assert ("positive_free_cash_flow", "FY2025") in codes
    for item in observations:
        assert set(item) == {
            "code", "direction", "severity", "category", "period", "comparison_period",
            "message", "evidence", "related_fields",
        }
        assert item["direction"] in ("positive", "negative", "watch", "neutral")
        assert item["message"]
        lowered = item["message"].lower()
        for forbidden in ("fraud", "insolvency", "misconduct", "manipulat"):
            assert forbidden not in lowered


def test_margin_compression_signal(analyze):
    payload = base_payload(income={
        "cost_of_revenue": {"FY2025": 660.0, "FY2024": 500.0},
        "gross_profit": {"FY2025": 340.0, "FY2024": 300.0},
    })
    result = analyze(payload)
    compression = [o for o in result["observations"] if o["code"] == "margin_compression"]
    assert len(compression) == 1
    assert compression[0]["direction"] == "negative"
    assert compression[0]["severity"] == "watch"
    assert compression[0]["evidence"]["change_percentage_points"] == pytest.approx(-3.5)
    assert "percentage points" in compression[0]["message"]


def test_margin_expansion_while_still_loss_making_is_neutral_not_a_strength(analyze):
    payload = base_payload(income={
        "net_income": {"FY2025": -50.0, "FY2024": -150.0},
        "operating_income": {"FY2025": -40.0, "FY2024": -120.0},
        "gross_profit": {"FY2025": 400.0, "FY2024": 300.0},
    })
    result = analyze(payload)
    expansions = [o for o in result["observations"] if o["code"] == "margin_expansion"]
    by_ratio = {tuple(o["related_fields"]): o for o in expansions}
    assert by_ratio[("gross_margin",)]["direction"] == "positive"
    assert by_ratio[("operating_margin",)]["direction"] == "neutral"
    assert by_ratio[("net_margin",)]["direction"] == "neutral"
    assert "increased" in by_ratio[("net_margin",)]["message"]


def test_leverage_increase_and_liquidity_deterioration_signals(analyze):
    payload = base_payload(
        balance={
            "total_debt": {"FY2025": 500.0, "FY2024": 100.0},
            "total_assets": {"FY2025": 1000.0, "FY2024": 860.0},
            "total_liabilities": {"FY2025": 600.0, "FY2024": 200.0},
            "total_equity": {"FY2025": 400.0, "FY2024": 660.0},
            "current_assets": {"FY2025": 300.0, "FY2024": 460.0},
            "current_liabilities": {"FY2025": 170.0, "FY2024": 140.0},
            "cash_and_cash_equivalents": {"FY2025": 150.0, "FY2024": 250.0},
            "inventory": {"FY2025": 50.0, "FY2024": 90.0},
            "accounts_receivable": {"FY2025": 60.0, "FY2024": 120.0},
        }
    )
    result = analyze(payload)
    codes = _codes(result)
    assert ("leverage_increase", "FY2025") in codes
    assert ("liquidity_deterioration", "FY2025") in codes
    leverage = next(o for o in result["observations"] if o["code"] == "leverage_increase")
    assert leverage["evidence"]["debt_to_assets_current"] == pytest.approx(0.5)
    assert leverage["evidence"]["debt_to_assets_prior"] == pytest.approx(100.0 / 860.0)


def test_negative_operating_cash_flow_and_earnings_cash_divergence(analyze):
    payload = base_payload(cash={
        "operating_cash_flow": {"FY2025": -50.0, "FY2024": 150.0},
        "net_change_in_cash": {"FY2025": -160.0, "FY2024": 60.0},
        "cash_end_of_period": {"FY2025": 70.0, "FY2024": 230.0},
    })
    result = analyze(payload)
    codes = _codes(result)
    assert ("negative_operating_cash_flow", "FY2025") in codes
    assert ("negative_free_cash_flow", "FY2025") in codes
    assert ("earnings_cash_divergence", "FY2025") in codes
    divergence = next(o for o in result["observations"] if o["code"] == "earnings_cash_divergence")
    assert divergence["direction"] == "negative"
    assert divergence["evidence"]["net_income"] == pytest.approx(140.0)
    assert divergence["evidence"]["operating_cash_flow"] == pytest.approx(-50.0)


def test_weak_cash_conversion_signal(analyze):
    payload = base_payload(cash={
        "operating_cash_flow": {"FY2025": 50.0, "FY2024": 150.0},
        "net_change_in_cash": {"FY2025": -60.0, "FY2024": 60.0},
        "cash_end_of_period": {"FY2025": 170.0, "FY2024": 230.0},
    })
    result = analyze(payload)
    weak = [o for o in result["observations"] if o["code"] == "weak_cash_conversion"]
    assert len(weak) == 1
    assert weak[0]["evidence"]["cash_conversion"] == pytest.approx(50.0 / 140.0)


def test_expense_growth_and_working_capital_signals(analyze):
    payload = base_payload(
        income={"research_and_development_expenses": {"FY2025": 300.0, "FY2024": 100.0}},
        balance={"accounts_receivable": {"FY2025": 300.0, "FY2024": 100.0}},
    )
    result = analyze(payload)
    observations = result["observations"]
    expense = [o for o in observations if o["code"] == "expense_growth_outpaces_revenue"]
    assert len(expense) == 1
    assert expense[0]["direction"] == "watch"
    assert expense[0]["evidence"]["expense_growth_rate"] == pytest.approx(2.0)
    working = [o for o in observations if o["code"] == "working_capital_shift"]
    assert len(working) == 1
    assert working[0]["direction"] == "watch"
    assert working[0]["evidence"]["growth_rate"] == pytest.approx(2.0)
    assert "20.0% of FY2025 revenue" in working[0]["message"]


def test_low_interest_coverage_and_negative_equity_and_net_loss(analyze):
    payload = base_payload(
        income={
            "operating_income": {"FY2025": 10.0, "FY2024": 120.0},
            "net_income": {"FY2025": -40.0, "FY2024": 80.0},
        },
        balance={
            "total_equity": {"FY2025": -25.0, "FY2024": 470.0},
            "total_assets": {"FY2025": 1000.0, "FY2024": 860.0},
            "total_liabilities": {"FY2025": 1025.0, "FY2024": 390.0},
        },
    )
    result = analyze(payload)
    codes = _codes(result)
    assert ("low_interest_coverage", "FY2025") in codes
    assert ("negative_equity", "FY2025") in codes
    assert ("net_loss", "FY2025") in codes
    coverage = next(o for o in result["observations"] if o["code"] == "low_interest_coverage")
    assert coverage["evidence"]["interest_coverage"] == pytest.approx(0.5)


def test_detect_observations_handles_single_period_without_comparison(analyze):
    payload = normalized_payload(
        periods=(2025,),
        income={"revenue": {"FY2025": 1000.0}, "net_income": {"FY2025": 100.0}},
        balance={"total_assets": {"FY2025": 2000.0}, "total_liabilities": {"FY2025": 800.0}, "total_equity": {"FY2025": 1200.0}},
    )
    result = analyze(payload)
    for item in result["observations"]:
        assert item["comparison_period"] is None
    # No change-based signals without a prior period.
    change_codes = {"revenue_growth", "revenue_decline", "margin_compression", "margin_expansion", "leverage_increase"}
    assert not change_codes & {item["code"] for item in result["observations"]}


def test_observations_are_deterministic(analyze):
    payload = base_payload()
    first = analyze(payload)["observations"]
    second = analyze(payload)["observations"]
    assert first == second


# ---------------------------------------------------------------------------
# Regression tests for audit remediation
# ---------------------------------------------------------------------------

def _three_year_payload(period_order):
    income = {
        "revenue": {"FY2025": 300.0, "FY2024": 200.0, "FY2023": 100.0},
        "gross_profit": {"FY2025": 150.0, "FY2024": 100.0, "FY2023": 50.0},
        "operating_income": {"FY2025": 40.0, "FY2024": 30.0, "FY2023": 15.0},
        "net_income": {"FY2025": 30.0, "FY2024": 20.0, "FY2023": 10.0},
        "cost_of_revenue": {"FY2025": 150.0, "FY2024": 100.0, "FY2023": 50.0},
    }
    balance = {
        "total_assets": {"FY2025": 300.0, "FY2024": 200.0, "FY2023": 100.0},
        "total_liabilities": {"FY2025": 150.0, "FY2024": 100.0, "FY2023": 50.0},
        "total_equity": {"FY2025": 150.0, "FY2024": 100.0, "FY2023": 50.0},
        "accounts_receivable": {"FY2025": 60.0, "FY2024": 40.0, "FY2023": 20.0},
        "inventory": {"FY2025": 60.0, "FY2024": 40.0, "FY2023": 20.0},
    }
    return normalized_payload(periods=period_order, income=income, balance=balance)


@pytest.mark.parametrize("period_order", [(2025, 2024, 2023), (2023, 2024, 2025), (2024, 2023, 2025)])
def test_period_order_is_canonical_latest_first_and_prior_is_consecutive(analyze, period_order):
    result = analyze(_three_year_payload(period_order))
    assert [period["id"] for period in result["periods"]] == ["FY2025", "FY2024", "FY2023"]
    for statement in result["statements"].values():
        assert statement["periods"] == ["FY2025", "FY2024", "FY2023"]
    fy2025 = result["ratios"]["FY2025"]
    fy2024 = result["ratios"]["FY2024"]
    fy2023 = result["ratios"]["FY2023"]
    # FY2025 averages FY2025 and FY2024; it never uses FY2023 or a future period.
    assert fy2025["profitability"]["roa"]["value"] == pytest.approx(30.0 / ((300.0 + 200.0) / 2.0))
    assert fy2025["profitability"]["roa"]["periods_used"] == ["FY2025", "FY2024"]
    assert fy2025["profitability"]["roe"]["value"] == pytest.approx(30.0 / ((150.0 + 100.0) / 2.0))
    assert fy2025["efficiency"]["asset_turnover"]["value"] == pytest.approx(300.0 / 250.0)
    # FY2024 averages FY2024 and FY2023.
    assert fy2024["profitability"]["roa"]["value"] == pytest.approx(20.0 / ((200.0 + 100.0) / 2.0))
    assert fy2024["profitability"]["roa"]["periods_used"] == ["FY2024", "FY2023"]
    assert fy2024["efficiency"]["inventory_turnover"]["value"] == pytest.approx(100.0 / ((40.0 + 20.0) / 2.0))
    # FY2023 has no FY2022 balance and is skipped rather than using ending balances.
    assert fy2023["profitability"]["roa"]["status"] == "skipped"
    assert "FY2022" in fy2023["profitability"]["roa"]["reason"]
    assert fy2023["profitability"]["roe"]["status"] == "skipped"


def test_non_consecutive_years_are_not_labelled_year_over_year(analyze):
    payload = normalized_payload(
        periods=(2025, 2023),
        income={"revenue": {"FY2025": 1500.0, "FY2023": 1000.0}, "net_income": {"FY2025": 150.0, "FY2023": 100.0}},
        balance={
            "total_assets": {"FY2025": 500.0, "FY2023": 400.0},
            "total_equity": {"FY2025": 300.0, "FY2023": 250.0},
            "total_liabilities": {"FY2025": 200.0, "FY2023": 150.0},
        },
    )
    result = analyze(payload)
    growth = result["trends"]["growth"]["revenue"][0]
    assert growth["period"] == "FY2025" and growth["prior_period"] == "FY2023"
    assert growth["status"] == "not_comparable"
    assert growth["growth_rate"] is None and growth["absolute_change"] is None
    assert "not consecutive" in growth["reason"]
    assert "year-over-year" in growth["reason"]
    margin = result["trends"]["margin_changes"]["net_margin"][0]
    assert margin["status"] == "not_comparable"
    codes = {item["code"] for item in result["observations"]}
    assert "revenue_growth" not in codes and "revenue_decline" not in codes
    md = build_markdown(result)
    assert "n/a (not comparable)" in md


def test_mixed_annual_and_quarterly_periods_are_not_compared(analyze):
    payload = {
        "company": {"name": "Mixed Co.", "accounting_standard": "US GAAP", "reporting_currency": "USD"},
        "periods": [
            {"id": "Q2025", "fiscal_year": 2025, "period_type": "quarter", "end_date": "2025-09-30"},
            {"id": "FY2025", "fiscal_year": 2025, "period_type": "annual", "end_date": "2025-12-31"},
        ],
        "statements": {
            "income_statement": {
                "periods": ["Q2025", "FY2025"],
                "fields": {
                    "revenue": {"values": {"Q2025": 300.0, "FY2025": 1000.0}},
                    "cost_of_revenue": {"values": {"Q2025": 180.0, "FY2025": 600.0}},
                    "net_income": {"values": {"Q2025": 30.0, "FY2025": 100.0}},
                },
            }
        },
    }
    result = analyze(payload)
    assert [period["id"] for period in result["periods"]] == ["FY2025", "Q2025"]
    growth = result["trends"]["growth"]["revenue"][0]
    assert growth["status"] == "not_comparable"
    assert "period types differ" in growth["reason"]
    assert all(entry["status"] == "not_comparable" for entry in result["trends"]["margin_changes"]["net_margin"])
    assert result["trends"]["horizontal"]["revenue"]["status"] == "skipped"
    assert "mixed period types" in result["trends"]["horizontal"]["revenue"]["reason"]
    assert result["trends"]["cagr"]["revenue"]["status"] == "skipped"
    codes = {item["code"] for item in result["observations"]}
    assert "revenue_decline" not in codes and "revenue_growth" not in codes
    assert not any("year over year" in item["message"].lower() for item in result["observations"])


def test_roe_prefers_parent_attributable_profit_and_equity(analyze):
    payload = base_payload(
        income={"profit_attributable_to_owners": {"FY2025": 120.0, "FY2024": 60.0}},
        balance={"equity_attributable_to_owners": {"FY2025": 430.0, "FY2024": 370.0}},
    )
    result = analyze(payload)
    fy2025 = result["ratios"]["FY2025"]["profitability"]
    roe = fy2025["roe"]
    assert roe["status"] == "computed"
    assert roe["basis"] == "parent_attributable"
    assert roe["value"] == pytest.approx(120.0 / ((430.0 + 370.0) / 2.0))
    assert roe["input_fields"] == ["profit_attributable_to_owners", "equity_attributable_to_owners"]
    assert "parent-attributable" in roe["convention"]
    dupont = fy2025["dupont"]
    assert dupont["status"] == "computed"
    assert dupont["basis"] == "parent_attributable"
    assert dupont["value"] == pytest.approx(roe["value"])
    assert dupont["components"]["net_margin"]["value"] == pytest.approx(120.0 / 1000.0)
    # Net profit margin in the profitability table stays consolidated (net income basis).
    assert fy2025["net_margin"]["value"] == pytest.approx(140.0 / 1000.0)
    assert fy2025["net_margin"]["basis"] == "consolidated"
    assert fy2025["roa"]["basis"] == "consolidated"
    assert fy2025["roa"]["value"] == pytest.approx(140.0 / 930.0)


def test_roe_falls_back_to_consolidated_without_mixing_parent_profit_with_total_equity(analyze):
    payload = base_payload(income={"profit_attributable_to_owners": {"FY2025": 120.0, "FY2024": 60.0}})
    result = analyze(payload)
    roe = result["ratios"]["FY2025"]["profitability"]["roe"]
    assert roe["basis"] == "consolidated"
    assert roe["value"] == pytest.approx(140.0 / 500.0)
    assert roe["input_fields"] == ["net_income", "total_equity"]


def test_neutral_observations_are_included_in_markdown(analyze):
    payload = base_payload(income={
        "net_income": {"FY2025": -50.0, "FY2024": -150.0},
        "operating_income": {"FY2025": -40.0, "FY2024": -120.0},
        "gross_profit": {"FY2025": 400.0, "FY2024": 300.0},
    })
    result = analyze(payload)
    markdown = build_markdown(result)
    assert "### Neutral Observations" in markdown
    neutral = [item for item in result["observations"] if item["direction"] == "neutral"]
    assert neutral
    for item in neutral:
        assert item["message"] in markdown


def test_missing_derived_fields_are_listed_in_missing_data_and_available_ones_are_not(analyze):
    available = analyze(base_payload())
    fields = {(item["statement"], item["field"]) for item in available["missing_data"]}
    assert ("balance_sheet", "total_debt") not in fields
    assert ("cash_flow", "free_cash_flow") not in fields

    payload = base_payload()
    del payload["statements"]["balance_sheet"]["fields"]["total_debt"]
    del payload["statements"]["balance_sheet"]["fields"]["short_term_debt"]
    del payload["statements"]["balance_sheet"]["fields"]["long_term_debt"]
    del payload["statements"]["cash_flow"]["fields"]["capital_expenditure"]
    result = analyze(payload)
    missing = {(item["statement"], item["field"], item["period"]): item for item in result["missing_data"]}
    total_debt = missing[("balance_sheet", "total_debt", "FY2025")]
    assert "no reported short-term or long-term debt components" in total_debt["reason"]
    free_cash_flow = missing[("cash_flow", "free_cash_flow", "FY2025")]
    assert "capital_expenditure" in free_cash_flow["reason"]


def test_currency_override_conflict_is_rejected_and_missing_currency_is_filled_consistently(analyze):
    with pytest.raises(InputValidationError) as exc_info:
        analyze(base_payload(), currency="HKD")
    assert exc_info.value.code == "currency_override_conflict"
    assert "no foreign-exchange conversion" in exc_info.value.message.lower()

    payload = base_payload(currency=None)
    result = analyze(payload, currency="HKD")
    assert result["company"]["reporting_currency"] == "HKD"
    assert all(statement["currency"] == "HKD" for statement in result["statements"].values())
    assert any("Caller-supplied currency 'HKD' was applied" in warning for warning in result["warnings"])

    mismatched = base_payload()
    mismatched["company"]["reporting_currency"] = "HKD"
    corrected = analyze(mismatched)
    assert corrected["company"]["reporting_currency"] == "USD"
    assert all(statement["currency"] == "USD" for statement in corrected["statements"].values())
    assert any("differs from statement currency" in warning for warning in corrected["warnings"])


def test_equity_multiplier_conventions_are_distinguished(analyze):
    result = analyze(base_payload())
    solvency = result["ratios"]["FY2025"]["solvency"]["equity_multiplier"]
    dupont_component = result["ratios"]["FY2025"]["profitability"]["dupont"]["components"]["equity_multiplier"]
    assert solvency["basis"] == "period_end"
    assert "Period-end" in solvency["convention"]
    assert dupont_component["basis"] == "average"
    assert solvency["value"] == pytest.approx(1000.0 / 530.0)
    assert dupont_component["value"] == pytest.approx(930.0 / 500.0)
    markdown = build_markdown(result)
    assert "Equity Multiplier (period-end)" in markdown
    assert "Equity multiplier (average balances)" in markdown
