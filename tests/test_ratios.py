"""Tests for financial ratio calculations."""
from __future__ import annotations

import pytest

from financial_calculator import (
    InputValidationError,
    cash_ratio,
    current_ratio,
    debt_to_assets,
    debt_to_equity,
    dividend_yield,
    equity_multiplier,
    ev_ebitda,
    financial_ratios,
    gross_margin,
    interest_coverage,
    net_margin,
    operating_margin,
    pb_ratio,
    pe_ratio,
    peg_ratio,
    ps_ratio,
    quick_ratio,
    roa,
    roe,
)

REL = 1e-12


# ---------------------------------------------------------------------------
# Individual ratios
# ---------------------------------------------------------------------------

def test_profitability_ratios(envelope_check):
    assert envelope_check(gross_margin(1000, 600), "gross_margin")["result"]["value"] == pytest.approx(0.40, rel=REL)
    assert operating_margin(1000, 250)["result"]["value"] == pytest.approx(0.25, rel=REL)
    assert net_margin(1000, 120)["result"]["value"] == pytest.approx(0.12, rel=REL)
    assert roa(120, 2000)["result"]["value"] == pytest.approx(0.06, rel=REL)
    assert roe(120, 800)["result"]["value"] == pytest.approx(0.15, rel=REL)


def test_profitability_negative_income_allowed():
    assert net_margin(1000, -50)["result"]["value"] == pytest.approx(-0.05, rel=REL)
    assert roe(-50, 800)["result"]["value"] == pytest.approx(-0.0625, rel=REL)
    assert gross_margin(1000, 1200)["result"]["value"] == pytest.approx(-0.20, rel=REL)


def test_profitability_invalid():
    with pytest.raises(InputValidationError):
        gross_margin(0, 600)
    with pytest.raises(InputValidationError):
        roa(100, 0)
    with pytest.raises(InputValidationError) as excinfo:
        roe(100, -50)
    assert "positive" in excinfo.value.message.lower()
    with pytest.raises(InputValidationError):
        net_margin(-1000, 50)


def test_liquidity_ratios(envelope_check):
    assert envelope_check(current_ratio(500, 250), "current_ratio")["result"]["value"] == pytest.approx(2.0, rel=REL)
    assert quick_ratio(500, 200, 250)["result"]["value"] == pytest.approx(1.2, rel=REL)
    assert cash_ratio(100, 250)["result"]["value"] == pytest.approx(0.4, rel=REL)


def test_liquidity_invalid():
    with pytest.raises(InputValidationError):
        current_ratio(500, 0)
    with pytest.raises(InputValidationError):
        quick_ratio(500, -10, 250)
    with pytest.raises(InputValidationError):
        cash_ratio(-1, 250)


def test_leverage_ratios(envelope_check):
    assert envelope_check(debt_to_equity(400, 800), "debt_to_equity")["result"]["value"] == pytest.approx(0.5, rel=REL)
    assert debt_to_assets(400, 1200)["result"]["value"] == pytest.approx(1 / 3, rel=REL)
    assert equity_multiplier(1200, 800)["result"]["value"] == pytest.approx(1.5, rel=REL)
    assert interest_coverage(300, 50)["result"]["value"] == pytest.approx(6.0, rel=REL)


def test_leverage_validation():
    with pytest.raises(InputValidationError):
        debt_to_equity(400, 0)
    with pytest.raises(InputValidationError):
        debt_to_equity(-100, 800)
    with pytest.raises(InputValidationError):
        equity_multiplier(1200, -800)
    with pytest.raises(InputValidationError):
        interest_coverage(300, 0)


def test_market_ratios(envelope_check):
    assert envelope_check(pe_ratio(50, 4), "pe_ratio")["result"]["value"] == pytest.approx(12.5, rel=REL)
    assert pb_ratio(50, 20)["result"]["value"] == pytest.approx(2.5, rel=REL)
    assert ps_ratio(50, 10)["result"]["value"] == pytest.approx(5.0, rel=REL)
    assert dividend_yield(2, 50)["result"]["value"] == pytest.approx(0.04, rel=REL)
    assert ev_ebitda(9000, 1000)["result"]["value"] == pytest.approx(9.0, rel=REL)
    assert peg_ratio(20, 0.10)["result"]["value"] == pytest.approx(2.0, rel=REL)


def test_peg_ratio_growth_is_decimal_not_percent():
    # 10% growth is 0.10; PEG = 20 / (0.10 * 100) = 2.0. Passing 10 is a 1000% growth rate.
    assert peg_ratio(20, 10)["result"]["value"] == pytest.approx(0.02, rel=REL)


def test_market_ratio_validation():
    with pytest.raises(InputValidationError):
        pe_ratio(50, -4)
    with pytest.raises(InputValidationError):
        pe_ratio(50, 0)
    with pytest.raises(InputValidationError):
        pb_ratio(50, -20)
    with pytest.raises(InputValidationError):
        ps_ratio(50, 0)
    with pytest.raises(InputValidationError):
        dividend_yield(-1, 50)
    with pytest.raises(InputValidationError):
        dividend_yield(2, 0)
    with pytest.raises(InputValidationError):
        ev_ebitda(9000, 0)
    with pytest.raises(InputValidationError):
        peg_ratio(20, 0)
    with pytest.raises(InputValidationError):
        peg_ratio(-20, 0.10)


# ---------------------------------------------------------------------------
# Batch interface
# ---------------------------------------------------------------------------

FULL_INPUTS = {
    "revenue": 1000,
    "cost_of_goods_sold": 600,
    "operating_income": 250,
    "net_income": 120,
    "total_assets": 2000,
    "shareholders_equity": 800,
    "current_assets": 500,
    "inventory": 200,
    "current_liabilities": 250,
    "cash_and_equivalents": 100,
    "total_debt": 400,
    "ebit": 300,
    "interest_expense": 50,
    "price_per_share": 50,
    "earnings_per_share": 4,
    "book_value_per_share": 20,
    "sales_per_share": 10,
    "dividend_per_share": 2,
    "enterprise_value": 9000,
    "ebitda": 1000,
    "earnings_growth_rate": 0.10,
}


def test_batch_computes_all_ratios_when_all_inputs_present(envelope_check):
    result = envelope_check(financial_ratios(FULL_INPUTS), "financial_ratios")
    computed = result["result"]["computed"]
    assert result["result"]["skipped"] == {}
    assert result["result"]["computed_count"] == 18
    assert result["result"]["skipped_count"] == 0
    assert computed["gross_margin"] == pytest.approx(0.40, rel=REL)
    assert computed["roe"] == pytest.approx(0.15, rel=REL)
    assert computed["quick_ratio"] == pytest.approx(1.2, rel=REL)
    assert computed["peg_ratio"] == pytest.approx(1.25, rel=REL)  # (50 / 4) / (0.10 * 100)
    assert computed["dividend_yield"] == pytest.approx(0.04, rel=REL)


def test_batch_reports_missing_inputs_without_inventing_them():
    partial = {
        "revenue": 1000,
        "cost_of_goods_sold": 600,
        "net_income": 120,
        "total_assets": 2000,
        "current_assets": 500,
        "current_liabilities": 250,
    }
    result = financial_ratios(partial)["result"]
    assert set(result["computed"]) == {"gross_margin", "net_margin", "roa", "current_ratio"}
    assert "shareholders_equity" in result["skipped"]["roe"]
    assert result["skipped"]["roe"].startswith("missing inputs:")
    assert "ebitda" in result["skipped"]["ev_ebitda"]
    assert result["skipped"]["quick_ratio"] == "missing inputs: inventory"
    assert result["computed_count"] == 4
    assert result["skipped_count"] == 14


def test_batch_reports_invalid_ratio_inputs_as_skipped():
    inputs = dict(FULL_INPUTS)
    inputs["shareholders_equity"] = -100  # ROE, D/E and equity multiplier become invalid
    inputs["earnings_per_share"] = 0  # P/E invalid
    result = financial_ratios(inputs)["result"]
    assert "roe" in result["skipped"]
    assert "debt_to_equity" in result["skipped"]
    assert "equity_multiplier" in result["skipped"]
    assert "pe_ratio" in result["skipped"]
    assert "positive" in result["skipped"]["roe"].lower()
    assert result["computed"]["gross_margin"] == pytest.approx(0.40, rel=REL)


def test_batch_rejects_unknown_inputs():
    with pytest.raises(InputValidationError) as excinfo:
        financial_ratios({"revenue": 1000, "ebitda_margin": 0.3})
    assert "ebitda_margin" in excinfo.value.details["unknown"]


def test_batch_requires_mapping():
    with pytest.raises(InputValidationError):
        financial_ratios([1, 2, 3])


def test_batch_percent_mode_converts_only_earnings_growth_rate():
    from financial_calculator import Calculator

    inputs = dict(FULL_INPUTS)
    inputs["earnings_growth_rate"] = 10  # 10% in percent mode
    converted = Calculator.calculate("financial_ratios", {"inputs": inputs}, rate_unit="percent")
    computed = converted["result"]["computed"]
    # P/E = 50 / 4 = 12.5 is a multiple and is not converted; growth 10 -> 0.10 gives PEG 1.25.
    assert computed["pe_ratio"] == pytest.approx(12.5, rel=REL)
    assert computed["peg_ratio"] == pytest.approx(1.25, rel=REL)
    assert converted["inputs"]["inputs"]["earnings_growth_rate"] == pytest.approx(0.10)
    assert converted["inputs"]["rate_unit_applied"] == "percent"

    # In decimal mode the same 10 is a 1000% growth rate, so PEG = 12.5 / (10 * 100).
    literal = Calculator.calculate("financial_ratios", {"inputs": inputs})["result"]["computed"]
    assert literal["peg_ratio"] == pytest.approx(0.0125, rel=REL)
