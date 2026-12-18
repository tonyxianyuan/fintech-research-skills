"""Tests for fixed-coupon bond valuation (coupon-date standard model)."""
from __future__ import annotations

import pytest

from financial_calculator import (
    InputValidationError,
    bond_price,
    bond_ytm,
    convexity,
    current_yield,
    macaulay_duration,
    modified_duration,
)

REL = 1e-12


def reference_price(face, coupon_rate, ytm, years, m=1):
    """Independent textbook price formula used as a reference."""
    n = int(round(years * m))
    y = ytm / m
    c = face * coupon_rate / m
    return sum(c / (1 + y) ** t for t in range(1, n + 1)) + face / (1 + y) ** n


# ---------------------------------------------------------------------------
# bond_price
# ---------------------------------------------------------------------------

def test_par_bond_annual_and_semiannual(envelope_check):
    annual = envelope_check(bond_price(1000, 0.08, 0.08, 5), "bond_price")
    assert annual["result"]["price"] == pytest.approx(1000.0, rel=1e-10)
    assert annual["result"]["coupon_payment"] == pytest.approx(80.0, rel=REL)
    assert annual["result"]["annual_coupon"] == pytest.approx(80.0, rel=REL)
    assert annual["result"]["number_of_periods"] == 5

    semi = bond_price(1000, 0.08, 0.08, 5, coupons_per_year=2)
    assert semi["result"]["price"] == pytest.approx(1000.0, rel=1e-10)
    assert semi["result"]["coupon_payment"] == pytest.approx(40.0, rel=REL)
    assert semi["result"]["number_of_periods"] == 10
    assert semi["result"]["periodic_yield"] == pytest.approx(0.04, rel=REL)


def test_premium_and_discount_bonds():
    premium = bond_price(1000, 0.08, 0.06, 5)["result"]["price"]
    discount = bond_price(1000, 0.08, 0.10, 5)["result"]["price"]
    assert premium == pytest.approx(reference_price(1000, 0.08, 0.06, 5), rel=REL)
    assert discount == pytest.approx(reference_price(1000, 0.08, 0.10, 5), rel=REL)
    assert premium > 1000.0
    assert discount < 1000.0
    assert premium == pytest.approx(1084.2472757113142, rel=1e-8)
    assert discount == pytest.approx(924.1842646118308, rel=1e-8)


def test_semiannual_bond_reference():
    price = bond_price(1000, 0.08, 0.06, 10, coupons_per_year=2)["result"]["price"]
    assert price == pytest.approx(reference_price(1000, 0.08, 0.06, 10, 2), rel=REL)
    assert price == pytest.approx(1148.7747486045546, rel=1e-8)


def test_zero_coupon_bond():
    price = bond_price(1000, 0.0, 0.06, 5)["result"]["price"]
    assert price == pytest.approx(1000 / 1.06 ** 5, rel=REL)
    assert price == pytest.approx(747.2581728660571, rel=1e-8)


def test_clean_dirty_accrued_on_coupon_date():
    result = bond_price(1000, 0.08, 0.06, 5)["result"]
    assert result["clean_price"] == result["price"]
    assert result["dirty_price"] == result["price"]
    assert result["accrued_interest"] == 0.0


def test_fractional_periods_are_rejected_not_approximated():
    with pytest.raises(InputValidationError) as excinfo:
        bond_price(1000, 0.08, 0.06, 2.25, coupons_per_year=2)
    assert "coupon" in excinfo.value.message.lower()
    # 2.5 years with semiannual coupons is exactly 5 coupon periods and is accepted.
    result = bond_price(1000, 0.08, 0.06, 2.5, coupons_per_year=2)
    assert result["result"]["number_of_periods"] == 5


def test_bond_price_invalid_inputs():
    with pytest.raises(InputValidationError):
        bond_price(0, 0.08, 0.08, 5)
    with pytest.raises(InputValidationError):
        bond_price(1000, -0.01, 0.08, 5)
    with pytest.raises(InputValidationError):
        bond_price(1000, 0.08, 0.08, 0)
    with pytest.raises(InputValidationError):
        bond_price(1000, 0.08, 0.08, 5, coupons_per_year=0)
    with pytest.raises(InputValidationError):
        bond_price(1000, 0.08, -2.0, 5, coupons_per_year=2)  # periodic yield = -1
    with pytest.raises(InputValidationError):
        bond_price(1000, 0.08, -1.0, 5)


def test_periodic_yield_domain_is_checked_after_conversion():
    # ytm = -1.5 with semiannual coupons gives periodic yield -0.75, which is valid (> -1).
    result = bond_price(1000, 0.08, -1.5, 5, coupons_per_year=2)
    assert result["result"]["periodic_yield"] == pytest.approx(-0.75, rel=REL)
    assert result["result"]["price"] > 0


# ---------------------------------------------------------------------------
# bond_ytm
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "coupon_rate, ytm, years, m",
    [
        (0.08, 0.08, 5, 1),
        (0.08, 0.06, 5, 1),
        (0.08, 0.10, 5, 1),
        (0.08, 0.06, 10, 2),
        (0.05, 0.0725, 7, 2),
        (0.0, 0.06, 5, 1),
        (0.12, 0.035, 3, 4),
    ],
)
def test_ytm_roundtrip_recovers_input_yield(coupon_rate, ytm, years, m):
    price = bond_price(1000, coupon_rate, ytm, years, coupons_per_year=m)["result"]["price"]
    recovered = bond_ytm(price, 1000, coupon_rate, years, coupons_per_year=m)
    assert recovered["result"]["ytm"] == pytest.approx(ytm, rel=1e-9)
    assert recovered["result"]["periodic_yield"] == pytest.approx(ytm / m, rel=1e-9)


def test_ytm_equals_coupon_rate_at_par(envelope_check):
    result = envelope_check(bond_ytm(1000, 1000, 0.08, 5), "bond_ytm")
    assert result["result"]["ytm"] == pytest.approx(0.08, rel=1e-10)
    assert result["result"]["ytm_annual_effective"] == pytest.approx(0.08, rel=1e-10)


def test_ytm_nominal_vs_effective_annual():
    price = reference_price(1000, 0.08, 0.06, 10, 2)
    result = bond_ytm(price, 1000, 0.08, 10, coupons_per_year=2)["result"]
    assert result["ytm"] == pytest.approx(0.06, rel=1e-9)
    assert result["ytm_annual_effective"] == pytest.approx(1.03 ** 2 - 1, rel=1e-9)
    assert result["periodic_yield"] == pytest.approx(0.03, rel=1e-9)


def test_ytm_discount_bond_reference():
    result = bond_ytm(900, 1000, 0.08, 5)["result"]
    ytm = result["ytm"]
    assert reference_price(1000, 0.08, ytm, 5) == pytest.approx(900.0, rel=1e-10)
    assert ytm == pytest.approx(0.10684245, rel=1e-6)


def test_ytm_invalid_inputs():
    with pytest.raises(InputValidationError):
        bond_ytm(0, 1000, 0.08, 5)
    with pytest.raises(InputValidationError):
        bond_ytm(-100, 1000, 0.08, 5)
    with pytest.raises(InputValidationError):
        bond_ytm(900, 1000, 0.08, 2.25, coupons_per_year=2)


# ---------------------------------------------------------------------------
# current_yield
# ---------------------------------------------------------------------------

def test_current_yield(envelope_check):
    result = envelope_check(current_yield(1000, 0.08, 900), "current_yield")
    assert result["result"]["current_yield"] == pytest.approx(80 / 900, rel=REL)
    assert result["result"]["annual_coupon"] == pytest.approx(80.0, rel=REL)


def test_current_yield_validation():
    with pytest.raises(InputValidationError):
        current_yield(1000, 0.08, 0)
    with pytest.raises(InputValidationError):
        current_yield(1000, -0.08, 900)


# ---------------------------------------------------------------------------
# Duration and convexity
# ---------------------------------------------------------------------------

def test_macaulay_modified_duration_textbook_annual(envelope_check):
    mac = envelope_check(macaulay_duration(1000, 0.08, 0.08, 5), "macaulay_duration")
    assert mac["result"]["macaulay_duration_years"] == pytest.approx(4.312126840044332, rel=1e-9)
    assert mac["result"]["macaulay_duration_periods"] == pytest.approx(4.312126840044332, rel=1e-9)

    mod = envelope_check(modified_duration(1000, 0.08, 0.08, 5), "modified_duration")
    assert mod["result"]["modified_duration_years"] == pytest.approx(4.312126840044332 / 1.08, rel=1e-9)
    assert mod["result"]["modified_duration_years"] == pytest.approx(3.992710037078085, rel=1e-9)


def test_convexity_textbook_annual(envelope_check):
    result = envelope_check(convexity(1000, 0.08, 0.08, 5), "convexity")
    assert result["result"]["convexity"] == pytest.approx(21.046547566564033, rel=1e-9)


def test_semiannual_duration_and_convexity_reference():
    face, coupon_rate, ytm, years, m = 1000, 0.08, 0.06, 10, 2
    n = years * m
    y = ytm / m
    c = face * coupon_rate / m
    flows = [c] * n
    flows[-1] += face
    price = sum(cf / (1 + y) ** t for t, cf in enumerate(flows, start=1))
    mac_periods = sum(t * cf / (1 + y) ** t for t, cf in enumerate(flows, start=1)) / price
    expected_mac_years = mac_periods / m
    expected_mod = expected_mac_years / (1 + y)
    expected_convexity = (
        sum(t * (t + 1) * cf / (1 + y) ** (t + 2) for t, cf in enumerate(flows, start=1))
        / price
        / m ** 2
    )
    assert macaulay_duration(face, coupon_rate, ytm, years, m)["result"]["macaulay_duration_years"] == pytest.approx(expected_mac_years, rel=REL)
    assert modified_duration(face, coupon_rate, ytm, years, m)["result"]["modified_duration_years"] == pytest.approx(expected_mod, rel=REL)
    assert convexity(face, coupon_rate, ytm, years, m)["result"]["convexity"] == pytest.approx(expected_convexity, rel=REL)


def test_zero_coupon_duration_equals_maturity():
    mac = macaulay_duration(1000, 0.0, 0.06, 5)["result"]["macaulay_duration_years"]
    mod = modified_duration(1000, 0.0, 0.06, 5)["result"]["modified_duration_years"]
    assert mac == pytest.approx(5.0, rel=1e-10)
    assert mod == pytest.approx(5.0 / 1.06, rel=1e-10)


def test_modified_duration_matches_finite_difference():
    face, coupon, ytm, years, m = 1000, 0.08, 0.06, 10, 2
    h = 1e-4
    p0 = bond_price(face, coupon, ytm, years, m)["result"]["price"]
    up = bond_price(face, coupon, ytm + h, years, m)["result"]["price"]
    down = bond_price(face, coupon, ytm - h, years, m)["result"]["price"]
    numeric_duration = -(up - down) / (2 * h * p0)
    analytic = modified_duration(face, coupon, ytm, years, m)["result"]["modified_duration_years"]
    assert analytic == pytest.approx(numeric_duration, rel=1e-5)


def test_convexity_matches_finite_difference():
    face, coupon, ytm, years, m = 1000, 0.08, 0.06, 10, 2
    h = 1e-4
    p0 = bond_price(face, coupon, ytm, years, m)["result"]["price"]
    up = bond_price(face, coupon, ytm + h, years, m)["result"]["price"]
    down = bond_price(face, coupon, ytm - h, years, m)["result"]["price"]
    numeric_convexity = (up + down - 2 * p0) / (h ** 2 * p0)
    analytic = convexity(face, coupon, ytm, years, m)["result"]["convexity"]
    assert analytic == pytest.approx(numeric_convexity, rel=1e-4)


def test_duration_convexity_second_order_price_approximation():
    face, coupon, ytm, years, m = 1000, 0.08, 0.06, 10, 2
    delta = 0.005  # parallel shift in nominal annual ytm
    p0 = bond_price(face, coupon, ytm, years, m)["result"]["price"]
    p1 = bond_price(face, coupon, ytm + delta, years, m)["result"]["price"]
    d_mod = modified_duration(face, coupon, ytm, years, m)["result"]["modified_duration_years"]
    conv = convexity(face, coupon, ytm, years, m)["result"]["convexity"]
    predicted = p0 * (-d_mod * delta + 0.5 * conv * delta ** 2)
    actual = p1 - p0
    assert predicted == pytest.approx(actual, rel=1e-3)


def test_duration_validation():
    with pytest.raises(InputValidationError):
        macaulay_duration(1000, 0.08, 0.06, 2.25, coupons_per_year=2)
    with pytest.raises(InputValidationError):
        convexity(1000, 0.08, -2.0, 5, coupons_per_year=2)
