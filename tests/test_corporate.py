"""Tests for corporate finance calculations."""
from __future__ import annotations

import pytest

from financial_calculator import (
    Calculator,
    InputValidationError,
    after_tax_cost_of_debt,
    capm,
    cost_of_equity,
    wacc,
)

REL = 1e-12


def test_capm_textbook(envelope_check):
    result = envelope_check(capm(0.04, 1.2, 0.06), "capm")
    assert result["result"]["cost_of_equity"] == pytest.approx(0.04 + 1.2 * 0.06, rel=REL)
    assert result["result"]["cost_of_equity"] == pytest.approx(0.112, rel=REL)


def test_capm_negative_beta_and_large_rates_allowed():
    assert capm(0.04, -0.5, 0.06)["result"]["cost_of_equity"] == pytest.approx(0.01, rel=REL)
    # Rates >= 1 are not rejected; no percentage guessing.
    assert capm(1.2, 1.0, 0.10)["result"]["cost_of_equity"] == pytest.approx(1.3, rel=REL)


def test_capm_invalid_inputs():
    with pytest.raises(InputValidationError):
        capm(-1.0, 1.0, 0.05)
    with pytest.raises(InputValidationError):
        capm(0.04, "1.2", 0.06)
    with pytest.raises(InputValidationError):
        capm(0.04, 1.2, -1.0)


def test_cost_of_equity_capm():
    result = cost_of_equity(method="capm", risk_free_rate=0.04, beta=1.2, market_risk_premium=0.06)
    assert result["calculation"] == "cost_of_equity"
    assert result["result"]["cost_of_equity"] == pytest.approx(0.112, rel=REL)
    assert result["result"]["method"] == "capm"


def test_cost_of_equity_dividend_growth():
    result = cost_of_equity(method="dividend_growth", dividend_per_share=2.0, price=40.0, growth_rate=0.05)
    assert result["result"]["cost_of_equity"] == pytest.approx(2.0 / 40.0 + 0.05, rel=REL)
    assert result["result"]["method"] == "dividend_growth"


def test_cost_of_equity_bond_yield_plus_premium():
    result = cost_of_equity(method="bond_yield_plus_premium", bond_yield=0.06, risk_premium=0.04)
    assert result["result"]["cost_of_equity"] == pytest.approx(0.10, rel=REL)


def test_cost_of_equity_validation():
    with pytest.raises(InputValidationError):
        cost_of_equity(method="capm", risk_free_rate=0.04, beta=1.2)
    with pytest.raises(InputValidationError):
        cost_of_equity(method="dividend_growth", dividend_per_share=2.0, price=0.0, growth_rate=0.05)
    with pytest.raises(InputValidationError):
        cost_of_equity(method="unknown")
    with pytest.raises(InputValidationError):
        cost_of_equity(method="bond_yield_plus_premium", bond_yield=0.06)


def test_after_tax_cost_of_debt(envelope_check):
    result = envelope_check(after_tax_cost_of_debt(0.08, 0.30), "after_tax_cost_of_debt")
    assert result["result"]["after_tax_cost_of_debt"] == pytest.approx(0.08 * 0.70, rel=REL)
    assert result["result"]["after_tax_cost_of_debt"] == pytest.approx(0.056, rel=REL)


def test_after_tax_cost_of_debt_tax_rate_is_not_guessed_as_percent():
    # 30 is not a valid decimal tax fraction; it must be rejected, not silently treated as 30%.
    with pytest.raises(InputValidationError):
        after_tax_cost_of_debt(0.08, 30)
    with pytest.raises(InputValidationError):
        after_tax_cost_of_debt(0.08, -0.1)
    with pytest.raises(InputValidationError):
        after_tax_cost_of_debt(0.08, 1.2)


def test_wacc_textbook(envelope_check):
    result = envelope_check(wacc(600, 400, 0.12, 0.08, 0.30), "wacc")
    expected = 0.6 * 0.12 + 0.4 * 0.08 * 0.70
    assert result["result"]["wacc"] == pytest.approx(expected, rel=REL)
    assert result["result"]["wacc"] == pytest.approx(0.0944, rel=REL)
    assert result["result"]["equity_weight"] == pytest.approx(0.6, rel=REL)
    assert result["result"]["debt_weight"] == pytest.approx(0.4, rel=REL)
    assert result["result"]["after_tax_cost_of_debt"] == pytest.approx(0.056, rel=REL)


def test_wacc_all_debt_company():
    result = wacc(0, 1000, 0.12, 0.08, 0.25)
    assert result["result"]["wacc"] == pytest.approx(0.08 * 0.75, rel=REL)
    assert result["result"]["equity_weight"] == 0.0


def test_wacc_invalid_inputs():
    with pytest.raises(InputValidationError):
        wacc(0, 0, 0.12, 0.08, 0.30)
    with pytest.raises(InputValidationError):
        wacc(-100, 500, 0.12, 0.08, 0.30)
    with pytest.raises(InputValidationError):
        wacc(600, -10, 0.12, 0.08, 0.30)
    with pytest.raises(InputValidationError):
        wacc(600, 400, 0.12, 0.08, 0.30 * 100)  # tax rate 30 is not auto-converted


def test_wacc_rate_unit_percent_conversion_is_explicit():
    inputs = {
        "equity_value": 600,
        "debt_value": 400,
        "cost_of_equity": 12,
        "cost_of_debt": 8,
        "tax_rate": 0.30,
    }
    # Default decimal mode: rates 12 and 8 are taken literally, not as percentages.
    literal = Calculator.calculate("wacc", inputs)
    assert literal["result"]["wacc"] == pytest.approx(0.6 * 12 + 0.4 * 8 * 0.7, rel=REL)
    assert literal["inputs"]["rate_unit_applied"] == "decimal"
    # Explicit percent mode: only 'rate' parameters are converted; tax_rate stays a fraction.
    percent = Calculator.calculate("wacc", inputs, rate_unit="percent")
    assert percent["result"]["wacc"] == pytest.approx(0.0944, rel=REL)
    assert percent["inputs"]["rate_unit_applied"] == "percent"
    assert any("rate_unit='percent'" in item for item in percent["assumptions"])
