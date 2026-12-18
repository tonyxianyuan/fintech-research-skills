"""Tests for time value of money calculations."""
from __future__ import annotations

import math

import pytest

from financial_calculator import (
    AmbiguousSolutionError,
    InputValidationError,
    UndefinedCalculationError,
    annuity_fv,
    annuity_payment,
    annuity_pv,
    ear,
    fv,
    growing_perpetuity_pv,
    irr,
    irr_candidates,
    npv,
    perpetuity_pv,
    pv,
)
from financial_calculator.tvm import _irr_roots, _positive_poly_roots

REL = 1e-12


# ---------------------------------------------------------------------------
# PV / FV
# ---------------------------------------------------------------------------

def test_pv_textbook_annual(envelope_check):
    result = envelope_check(pv(1000, 0.08, 5), "pv")
    expected = 1000 / 1.08 ** 5
    assert result["result"]["present_value"] == pytest.approx(expected, rel=REL)
    assert result["result"]["present_value"] == pytest.approx(680.5831970337529, rel=1e-10)
    assert result["units"]["present_value"] == "currency"


def test_fv_textbook_annual(envelope_check):
    result = envelope_check(fv(1000, 0.08, 5), "fv")
    expected = 1000 * 1.08 ** 5
    assert result["result"]["future_value"] == pytest.approx(expected, rel=REL)
    assert result["result"]["future_value"] == pytest.approx(1469.3280768, rel=1e-10)


def test_fv_compounded_monthly():
    result = fv(1000, 0.12, 5, compounding_frequency=12)
    expected = 1000 * (1 + 0.12 / 12) ** 60
    assert result["result"]["future_value"] == pytest.approx(expected, rel=REL)
    assert result["result"]["future_value"] == pytest.approx(1816.6966985640913, rel=1e-10)


def test_pv_compounded_quarterly():
    result = pv(5000, 0.06, 4, compounding_frequency=4)
    expected = 5000 / (1 + 0.06 / 4) ** 16
    assert result["result"]["present_value"] == pytest.approx(expected, rel=REL)


def test_pv_fv_roundtrip():
    forward = fv(2500, 0.075, 7, compounding_frequency=12)["result"]["future_value"]
    back = pv(forward, 0.075, 7, compounding_frequency=12)["result"]["present_value"]
    assert back == pytest.approx(2500.0, rel=1e-10)


def test_zero_rate_and_zero_years():
    assert pv(1000, 0.0, 10)["result"]["present_value"] == pytest.approx(1000.0)
    assert fv(1000, 0.0, 10)["result"]["future_value"] == pytest.approx(1000.0)
    assert fv(1000, 0.05, 0)["result"]["future_value"] == pytest.approx(1000.0)


def test_fractional_years_supported():
    result = fv(1000, 0.10, 1.5)
    assert result["result"]["future_value"] == pytest.approx(1000 * 1.1 ** 1.5, rel=REL)


def test_rates_above_one_are_not_rejected():
    # 150% is a mathematically valid decimal rate; the model must not guess percentages.
    assert pv(1000, 8, 5)["result"]["present_value"] == pytest.approx(1000 / 9 ** 5, rel=REL)
    assert fv(1000, 2.0, 2)["result"]["future_value"] == pytest.approx(9000.0, rel=REL)


def test_pv_invalid_inputs():
    with pytest.raises(InputValidationError):
        pv(1000, -1.0, 5)  # periodic rate = -100% -> division by zero
    with pytest.raises(InputValidationError):
        pv(1000, -2.0, 5, compounding_frequency=2)  # periodic rate = -1
    with pytest.raises(InputValidationError):
        pv(1000, 0.05, -1)  # negative time
    with pytest.raises(InputValidationError):
        pv(1000, 0.05, 5, compounding_frequency=0)
    with pytest.raises(InputValidationError):
        pv(1000, 0.05, 5, compounding_frequency=1.5)
    with pytest.raises(InputValidationError):
        pv("1000", 0.05, 5)  # strings are rejected, not parsed


# ---------------------------------------------------------------------------
# EAR
# ---------------------------------------------------------------------------

def test_ear_monthly():
    result = ear(0.12, 12)
    assert result["result"]["effective_annual_rate"] == pytest.approx(0.12682503013196977, rel=1e-12)
    assert result["result"]["periodic_rate"] == pytest.approx(0.01, rel=REL)


def test_ear_annual_is_identity():
    assert ear(0.08, 1)["result"]["effective_annual_rate"] == pytest.approx(0.08, rel=REL)


def test_ear_continuous():
    result = ear(0.12, continuous=True)
    assert result["result"]["effective_annual_rate"] == pytest.approx(math.exp(0.12) - 1, rel=REL)
    assert "periodic_rate" not in result["result"]


def test_ear_large_rate_allowed():
    # A 150% nominal rate is valid; no percentage guessing.
    assert ear(1.5, 1)["result"]["effective_annual_rate"] == pytest.approx(1.5, rel=REL)


def test_ear_invalid():
    with pytest.raises(InputValidationError):
        ear(0.12, 0)
    with pytest.raises(InputValidationError):
        ear(-2.0, 2)  # periodic rate = -1


# ---------------------------------------------------------------------------
# NPV
# ---------------------------------------------------------------------------

def test_npv_textbook(envelope_check):
    result = envelope_check(npv([-100, 60, 60], 0.10), "npv")
    expected = -100 + 60 / 1.1 + 60 / 1.21
    assert result["result"]["npv"] == pytest.approx(expected, rel=REL)
    assert result["result"]["npv"] == pytest.approx(4.132231404958678, rel=1e-10)
    assert result["result"]["number_of_periods"] == 3
    assert result["result"]["periodic_discount_rate"] == pytest.approx(0.10)


def test_npv_first_cash_flow_at_t0():
    result = npv([100, 100], 0.10)
    assert result["result"]["npv"] == pytest.approx(100 + 100 / 1.1, rel=REL)


def test_npv_periodic_rate_from_periods_per_year():
    flows = [-1000, 300, 300, 300, 300]
    result = npv(flows, 0.12, periods_per_year=12)
    r = 0.12 / 12
    expected = sum(cf / (1 + r) ** t for t, cf in enumerate(flows))
    assert result["result"]["npv"] == pytest.approx(expected, rel=REL)
    assert result["result"]["periodic_discount_rate"] == pytest.approx(0.01)


def test_npv_zero_rate_is_sum():
    assert npv([-100, 50, 70], 0.0)["result"]["npv"] == pytest.approx(20.0)


def test_npv_rate_above_one_not_rejected():
    flows = [-100, 1000]
    assert npv(flows, 9.0)["result"]["npv"] == pytest.approx(-100 + 1000 / 10.0, rel=REL)


def test_npv_invalid_inputs():
    with pytest.raises(InputValidationError):
        npv([], 0.10)
    with pytest.raises(InputValidationError):
        npv([-100, 50], -1.0)
    with pytest.raises(InputValidationError):
        npv([-100, 50], -2.0, periods_per_year=2)
    with pytest.raises(InputValidationError):
        npv("not a list", 0.10)
    with pytest.raises(InputValidationError):
        npv([-100, "50"], 0.10)
    with pytest.raises(InputValidationError):
        npv([-100, float("nan")], 0.10)
    with pytest.raises(InputValidationError):
        npv([-100, 50], 0.10, periods_per_year=0)


# ---------------------------------------------------------------------------
# IRR
# ---------------------------------------------------------------------------

def test_irr_conventional(envelope_check):
    result = envelope_check(irr([-100, 60, 60]), "irr")
    r = result["result"]["irr_periodic"]
    assert r == pytest.approx(0.1306623862918075, rel=1e-10)
    assert result["result"]["number_of_roots"] == 1
    assert result["result"]["ambiguous"] is False
    # Independent check: NPV at the IRR is zero.
    assert npv([-100, 60, 60], r)["result"]["npv"] == pytest.approx(0.0, abs=1e-9)


def test_irr_annualisation_effective_vs_nominal():
    flows = [-1000, 300, 300, 300, 300]
    result = irr(flows, periods_per_year=12)
    r = result["result"]["irr_periodic"]
    assert result["result"]["irr_annual_effective"] == pytest.approx((1 + r) ** 12 - 1, rel=1e-10)
    assert result["result"]["irr_annual_nominal"] == pytest.approx(r * 12, rel=1e-10)
    assert result["result"]["irr_annual_effective"] != pytest.approx(result["result"]["irr_annual_nominal"])
    assert npv(flows, r, periods_per_year=1)["result"]["npv"] == pytest.approx(0.0, abs=1e-8)


def test_irr_multiple_roots_raise_instead_of_picking_one():
    # NPV(r) = -100 + 230/(1+r) - 132/(1+r)^2 has roots r = 10% and r = 20%.
    with pytest.raises(AmbiguousSolutionError) as excinfo:
        irr([-100, 230, -132])
    details = excinfo.value.details
    assert details["sign_changes"] == 2
    assert details["roots_periodic"] == pytest.approx([0.10, 0.20], rel=1e-9)
    assert "irr_candidates" in (excinfo.value.hint or "")


def test_irr_multiple_roots_allow_multiple_returns_all_flagged():
    result = irr([-100, 230, -132], allow_multiple=True)
    assert result["result"]["ambiguous"] is True
    assert result["result"]["number_of_roots"] == 2
    assert result["result"]["irr_periodic"] == pytest.approx([0.10, 0.20], rel=1e-9)
    assert any("Multiple real roots" in item for item in result["assumptions"])
    for r in result["result"]["irr_periodic"]:
        assert npv([-100, 230, -132], r)["result"]["npv"] == pytest.approx(0.0, abs=1e-8)


def test_irr_double_root_is_detected():
    # NPV(x) = -100 + 220x - 121x^2 = -(10 - 11x)^2 -> double root at r = 10%.
    result = irr([-100, 220, -121])
    assert result["result"]["number_of_roots"] == 1
    assert result["result"]["irr_periodic"] == pytest.approx(0.10, rel=1e-7)
    assert result["result"]["ambiguous"] is False


def test_irr_no_real_root():
    with pytest.raises(UndefinedCalculationError) as excinfo:
        irr([-100, 250, -160])
    assert excinfo.value.details["sign_changes"] == 2
    candidates = irr_candidates([-100, 250, -160])
    assert candidates["result"]["number_of_roots"] == 0
    assert candidates["result"]["ambiguous"] is False


def test_irr_no_sign_change_is_undefined():
    with pytest.raises(UndefinedCalculationError):
        irr([100, 200, 300])
    with pytest.raises(UndefinedCalculationError):
        irr([-100, -200])


def test_irr_requires_at_least_two_cash_flows():
    with pytest.raises(InputValidationError):
        irr([-100])


def test_irr_nonconventional_with_single_root_is_flagged():
    # Three sign changes but P'(x) > 0 for all x > 0, so exactly one real root.
    flows = [-100, 350, -400, 200]
    result = irr(flows)
    assert result["result"]["number_of_roots"] == 1
    assert result["result"]["ambiguous"] is False
    r = result["result"]["irr_periodic"]
    assert npv(flows, r)["result"]["npv"] == pytest.approx(0.0, abs=1e-8)
    assert any("non-conventional" in item for item in result["assumptions"])


def test_irr_candidates_lists_multiple_roots():
    result = irr_candidates([-1, 3, -2])  # roots r = 0 and r = 1
    assert result["result"]["number_of_roots"] == 2
    assert result["result"]["roots_periodic"] == pytest.approx([0.0, 1.0], abs=1e-9)
    assert result["result"]["ambiguous"] is True
    assert result["result"]["sign_changes"] == 2


def test_irr_negative_root_allowed():
    # [-100, 50] -> 50/(1+r) = 100 -> r = -0.5
    result = irr([-100, 50])
    assert result["result"]["irr_periodic"] == pytest.approx(-0.5, rel=1e-9)


def test_irr_leading_zero_cash_flows():
    # A zero at t = 0 simply shifts the polynomial degree.
    flows = [0, -100, 110]
    result = irr(flows)
    assert npv(flows, result["result"]["irr_periodic"])["result"]["npv"] == pytest.approx(0.0, abs=1e-8)


def test_positive_poly_roots_reference():
    # (x - 1)(x - 2)(x + 3) = x^3 - 7x^2 + 6? expand: (x^2-3x+2)(x+3)= x^3+3x^2-3x^2-9x+2x+6 = x^3 -7x + 6
    roots = _positive_poly_roots([6.0, -7.0, 0.0, 1.0])
    assert roots == pytest.approx([1.0, 2.0], rel=1e-12)


def test_irr_roots_ignores_non_positive_substitution_roots():
    # Polynomial roots in x = 1/(1+r) at x = -1 and x = 0.5: only x = 0.5 is valid (r = 1).
    # P(x) = (x + 1)(2x - 1) = 2x^2 + x - 1 -> cash flows [-1, 1, 2]
    assert _irr_roots([-1.0, 1.0, 2.0]) == pytest.approx([1.0], rel=1e-12)


# ---------------------------------------------------------------------------
# Annuities
# ---------------------------------------------------------------------------

def test_annuity_pv_ordinary_and_due(envelope_check):
    ordinary = envelope_check(annuity_pv(100, 0.08, 5), "annuity_pv")
    expected = 100 * (1 - 1.08 ** -5) / 0.08
    assert ordinary["result"]["present_value"] == pytest.approx(expected, rel=REL)
    assert ordinary["result"]["present_value"] == pytest.approx(399.271004, rel=1e-8)
    assert ordinary["result"]["number_of_payments"] == 5

    due = annuity_pv(100, 0.08, 5, timing="begin")
    assert due["result"]["present_value"] == pytest.approx(expected * 1.08, rel=REL)


def test_annuity_fv_ordinary_and_due(envelope_check):
    ordinary = envelope_check(annuity_fv(100, 0.08, 5), "annuity_fv")
    expected = 100 * (1.08 ** 5 - 1) / 0.08
    assert ordinary["result"]["future_value"] == pytest.approx(expected, rel=REL)
    assert ordinary["result"]["future_value"] == pytest.approx(586.660096, rel=1e-8)
    due = annuity_fv(100, 0.08, 5, timing="begin")
    assert due["result"]["future_value"] == pytest.approx(expected * 1.08, rel=REL)


def test_annuity_zero_rate():
    assert annuity_pv(100, 0.0, 5)["result"]["present_value"] == pytest.approx(500.0)
    assert annuity_fv(100, 0.0, 5)["result"]["future_value"] == pytest.approx(500.0)
    assert annuity_payment(0.0, 30, present_value=100000)["result"]["payment"] == pytest.approx(100000 / 30)


def test_annuity_monthly_compounding():
    result = annuity_pv(500, 0.06, 10, compounding_frequency=12)
    r = 0.06 / 12
    n = 120
    expected = 500 * (1 - (1 + r) ** -n) / r
    assert result["result"]["present_value"] == pytest.approx(expected, rel=REL)
    assert result["result"]["number_of_payments"] == 120


def test_annuity_pv_invalid():
    with pytest.raises(InputValidationError):
        annuity_pv(100, 0.08, 0)
    with pytest.raises(InputValidationError):
        annuity_pv(100, 0.08, 5, timing="middle")
    with pytest.raises(InputValidationError):
        annuity_pv(100, -1.0, 5)


def test_annuity_payment_loan_textbook(envelope_check):
    result = envelope_check(annuity_payment(0.06, 30, present_value=100000), "annuity_payment")
    expected = 100000 * 0.06 / (1 - 1.06 ** -30)
    assert result["result"]["payment"] == pytest.approx(expected, rel=REL)
    assert result["result"]["payment"] == pytest.approx(7264.887, rel=1e-6)
    assert result["result"]["annuity_kind"] == "loan"


def test_annuity_payment_mortgage_monthly():
    result = annuity_payment(0.06, 30, compounding_frequency=12, present_value=100000)
    r = 0.06 / 12
    expected = 100000 * r / (1 - (1 + r) ** -360)
    assert result["result"]["payment"] == pytest.approx(expected, rel=REL)
    assert result["result"]["payment"] == pytest.approx(599.550525, rel=1e-7)


def test_annuity_payment_sinking_fund():
    result = annuity_payment(0.06, 10, future_value=100000)
    expected = 100000 * 0.06 / (1.06 ** 10 - 1)
    assert result["result"]["payment"] == pytest.approx(expected, rel=REL)
    assert result["result"]["annuity_kind"] == "sinking_fund"


def test_annuity_payment_due_and_validation():
    ordinary = annuity_payment(0.08, 5, present_value=10000)["result"]["payment"]
    due = annuity_payment(0.08, 5, present_value=10000, timing="begin")["result"]["payment"]
    assert due == pytest.approx(ordinary / 1.08, rel=REL)
    with pytest.raises(InputValidationError):
        annuity_payment(0.08, 5)
    with pytest.raises(InputValidationError):
        annuity_payment(0.08, 5, present_value=10000, future_value=10000)
    with pytest.raises(InputValidationError):
        annuity_payment(0.08, 0, present_value=10000)


def test_annuity_consistency_fv_equals_pv_compounded():
    pv_value = annuity_pv(100, 0.07, 8)["result"]["present_value"]
    fv_value = annuity_fv(100, 0.07, 8)["result"]["future_value"]
    assert fv_value == pytest.approx(pv_value * 1.07 ** 8, rel=1e-10)


# ---------------------------------------------------------------------------
# Perpetuities
# ---------------------------------------------------------------------------

def test_perpetuity_pv(envelope_check):
    result = envelope_check(perpetuity_pv(100, 0.08), "perpetuity_pv")
    assert result["result"]["present_value"] == pytest.approx(1250.0, rel=REL)


def test_perpetuity_invalid_rate():
    with pytest.raises(UndefinedCalculationError):
        perpetuity_pv(100, 0.0)
    with pytest.raises(UndefinedCalculationError):
        perpetuity_pv(100, -0.05)


def test_growing_perpetuity_pv(envelope_check):
    result = envelope_check(growing_perpetuity_pv(2, 0.10, 0.04), "growing_perpetuity_pv")
    assert result["result"]["present_value"] == pytest.approx(2 / 0.06, rel=REL)


def test_growing_perpetuity_requires_rate_above_growth():
    with pytest.raises(UndefinedCalculationError):
        growing_perpetuity_pv(2, 0.05, 0.05)
    with pytest.raises(UndefinedCalculationError):
        growing_perpetuity_pv(2, 0.04, 0.05)


def test_growing_perpetuity_matches_dividend_discount_identity():
    # Growing perpetuity with PMT = D1 is the Gordon growth model.
    p = growing_perpetuity_pv(3, 0.10, 0.05)["result"]["present_value"]
    assert p == pytest.approx(60.0, rel=REL)


def test_growing_perpetuity_negative_growth_allowed():
    result = growing_perpetuity_pv(100, 0.10, -0.02)
    assert result["result"]["present_value"] == pytest.approx(100 / 0.12, rel=REL)
