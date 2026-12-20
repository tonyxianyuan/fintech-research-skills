"""Tests for IRR conditioning, high-degree cash flows and MIRR."""
from __future__ import annotations

import math

import pytest

from financial_calculator import (
    AmbiguousSolutionError,
    CalculationError,
    Calculator,
    InputValidationError,
    UndefinedCalculationError,
    irr,
    irr_candidates,
    mirr,
    npv,
)

REL = 1e-9


def reference_mirr(flows, finance_rate, reinvestment_rate, m=1):
    fr = finance_rate / m
    rr = reinvestment_rate / m
    n = len(flows) - 1
    pv_negative = sum(cf / (1 + fr) ** t for t, cf in enumerate(flows) if cf < 0)
    fv_positive = sum(cf * (1 + rr) ** (n - t) for t, cf in enumerate(flows) if cf > 0)
    return (fv_positive / (-pv_negative)) ** (1.0 / n) - 1.0


# ---------------------------------------------------------------------------
# MIRR
# ---------------------------------------------------------------------------

def test_mirr_reference_conventional(envelope_check):
    flows = [-1000, 500, 400, 300, 200]
    result = envelope_check(mirr(flows, 0.10, 0.12), "mirr")
    expected = reference_mirr(flows, 0.10, 0.12)
    assert result["result"]["mirr_periodic"] == pytest.approx(expected, rel=REL)
    assert result["result"]["number_of_periods"] == 4
    assert result["result"]["pv_negative_cash_flows"] == pytest.approx(-1000.0, rel=REL)
    assert result["result"]["fv_positive_cash_flows"] == pytest.approx(
        500 * 1.12 ** 3 + 400 * 1.12 ** 2 + 300 * 1.12 + 200, rel=REL
    )
    assert 0.10 < result["result"]["mirr_periodic"] < irr(flows)["result"]["irr_periodic"]


def test_mirr_reference_with_later_negative_flow():
    flows = [-1000, 600, -200, 800]
    result = mirr(flows, 0.10, 0.12)["result"]
    expected_pv = -1000 + (-200) / 1.1 ** 2
    expected_fv = 600 * 1.12 ** 2 + 800
    assert result["pv_negative_cash_flows"] == pytest.approx(expected_pv, rel=REL)
    assert result["fv_positive_cash_flows"] == pytest.approx(expected_fv, rel=REL)
    assert result["mirr_periodic"] == pytest.approx((expected_fv / (-expected_pv)) ** (1 / 3) - 1, rel=REL)


def test_mirr_resolves_nonconventional_ambiguity():
    flows = [-100, 230, -132]  # two IRRs (10% and 20%)
    with pytest.raises(AmbiguousSolutionError):
        irr(flows)
    result = mirr(flows, 0.10, 0.10)["result"]
    assert result["mirr_periodic"] == pytest.approx(reference_mirr(flows, 0.10, 0.10), rel=REL)


def test_mirr_monthly_and_annualisation():
    flows = [-1000, 200, 200, 200, 200, 200, 200]
    result = mirr(flows, 0.06, 0.06, periods_per_year=12)["result"]
    periodic = reference_mirr(flows, 0.06, 0.06, m=12)
    assert result["mirr_periodic"] == pytest.approx(periodic, rel=REL)
    assert result["mirr_annual_effective"] == pytest.approx((1 + periodic) ** 12 - 1, rel=REL)
    assert result["mirr_annual_nominal"] == pytest.approx(periodic * 12, rel=REL)
    # For a positive periodic MIRR, effective annualisation exceeds simple nominal annualisation.
    assert result["mirr_annual_effective"] > result["mirr_annual_nominal"]


def test_mirr_percent_rate_unit_is_explicit():
    flows = [-1000, 500, 400, 300, 200]
    decimal = mirr(flows, 0.10, 0.12)["result"]["mirr_periodic"]
    converted = Calculator.calculate(
        "mirr",
        {"cash_flows": flows, "finance_rate": 10, "reinvestment_rate": 12},
        rate_unit="percent",
    )
    assert converted["result"]["mirr_periodic"] == pytest.approx(decimal, rel=1e-12)


def test_mirr_validation():
    with pytest.raises(UndefinedCalculationError):
        mirr([100, 200, 300], 0.10, 0.12)
    with pytest.raises(UndefinedCalculationError):
        mirr([-100, -200], 0.10, 0.12)
    with pytest.raises(InputValidationError):
        mirr([-100, 200], -1.0, 0.10)
    with pytest.raises(InputValidationError):
        mirr([-100, 200], 0.10, -1.0)
    with pytest.raises(InputValidationError):
        mirr([-100, 200], -2.0, 0.10, periods_per_year=2)  # periodic -1
    with pytest.raises(InputValidationError):
        mirr([-100], 0.10, 0.12)
    # Periodic rates above -1 are allowed after frequency conversion (nominal -1.5 with m=2 -> -0.75).
    assert mirr([-100, 200], -1.5, 0.10, periods_per_year=2)["result"]["mirr_periodic"] < 10


# ---------------------------------------------------------------------------
# IRR conditioning diagnostics
# ---------------------------------------------------------------------------

def test_double_root_is_flagged_ill_conditioned():
    result = irr([-100, 220, -121])["result"]
    assert result["irr_periodic"] == pytest.approx(0.10, rel=1e-7)
    assert result["ill_conditioned"] is True
    assert result["condition_number"] < 1e-6
    assert result["ambiguous"] is False


def test_simple_root_is_not_flagged():
    result = irr([-100, 60, 60])["result"]
    assert result["ill_conditioned"] is False
    assert result["condition_number"] > 1e-3


def test_candidates_report_condition_numbers():
    result = irr_candidates([-100, 230, -132])["result"]
    assert result["number_of_roots"] == 2
    assert len(result["condition_numbers"]) == 2
    assert all(math.isfinite(value) for value in result["condition_numbers"])
    assert result["ill_conditioned"] is False
    double = irr_candidates([-100, 220, -121])["result"]
    assert double["ill_conditioned"] is True
    assert double["condition_numbers"][0] < 1e-6


def test_ambiguous_error_includes_condition_numbers_and_mirr_hint():
    with pytest.raises(AmbiguousSolutionError) as excinfo:
        irr([-100, 230, -132])
    assert len(excinfo.value.details["condition_numbers"]) == 2
    assert "mirr" in (excinfo.value.hint or "")


# ---------------------------------------------------------------------------
# High-degree cash flows and r-space precision
# ---------------------------------------------------------------------------

def test_high_degree_conventional_is_fast_and_accurate():
    flows = [-200000] + [1200] * 360
    result = irr(flows)["result"]
    r = result["irr_periodic"]
    assert 0.004 < r < 0.006
    assert result["number_of_roots"] == 1
    assert result["ill_conditioned"] is False
    assert npv(flows, r)["result"]["npv"] == pytest.approx(0.0, abs=1e-6)


def test_very_high_degree_conventional_no_degree_limit():
    flows = [-1000000] + [1000] * 5000
    result = irr(flows)["result"]
    r = result["irr_periodic"]
    assert r > 0.0
    assert npv(flows, r)["result"]["npv"] == pytest.approx(0.0, abs=1e-4)


def test_high_degree_nonconventional_is_rejected_with_mirr_hint():
    flows = [-1000.0] + [200.0 if index % 2 else -250.0 for index in range(1, 402)]
    assert len(flows) == 402  # degree 401 > 400
    with pytest.raises(CalculationError) as excinfo:
        irr(flows)
    assert "mirr" in (excinfo.value.hint or "").lower()
    with pytest.raises(CalculationError):
        irr_candidates(flows)


def test_nonconventional_at_degree_limit_is_solved():
    flows = [-1000.0] + [200.0] * 399 + [-500.0]
    assert len(flows) == 401  # degree 400, two sign changes
    result = irr_candidates(flows)["result"]
    roots = result["roots_periodic"]
    assert result["number_of_roots"] == len(roots)
    assert roots
    for root in roots:
        assert math.isfinite(root) and root > -1
        scale = sum(abs(cf) / (1 + root) ** t for t, cf in enumerate(flows))
        assert abs(npv(flows, root)["result"]["npv"]) <= 1e-6 * scale


def test_root_near_zero_precision():
    target = 1e-6
    flows = [-100.0, 50.0, 100.0 * (1 + target) ** 2 - 50.0 * (1 + target)]
    result = irr(flows)["result"]
    assert result["irr_periodic"] == pytest.approx(target, rel=1e-5)
    assert npv(flows, result["irr_periodic"])["result"]["npv"] == pytest.approx(0.0, abs=1e-10)


def test_exact_zero_irr():
    result = irr([-100.0, 50.0, 50.0])["result"]
    assert result["irr_periodic"] == pytest.approx(0.0, abs=1e-12)
    assert result["ill_conditioned"] is False
