"""Tests for date-based bond valuation (settlement, accrued interest, day counts)."""
from __future__ import annotations

from datetime import date

import pytest

from financial_calculator import (
    Calculator,
    InputValidationError,
    accrued_interest,
    bond_price,
    bond_price_on_date,
    bond_ytm_on_date,
    convexity,
    convexity_on_date,
    macaulay_duration,
    macaulay_duration_on_date,
    modified_duration,
    modified_duration_on_date,
)
from financial_calculator.bond_dated import DAY_COUNTS

REL = 1e-10


def f_actual_actual(last_coupon, next_coupon, settlement):
    last = date.fromisoformat(last_coupon)
    nxt = date.fromisoformat(next_coupon)
    settle = date.fromisoformat(settlement)
    return (settle - last).days / (nxt - last).days


# ---------------------------------------------------------------------------
# accrued_interest
# ---------------------------------------------------------------------------

def test_accrued_interest_actual_actual(envelope_check):
    result = envelope_check(
        accrued_interest(1000, 0.08, "2026-07-01", "2026-10-01", coupons_per_year=2, day_count="actual/actual"),
        "accrued_interest",
    )
    f = f_actual_actual("2026-04-01", "2026-10-01", "2026-07-01")
    assert f == pytest.approx(91 / 183, rel=REL)
    assert result["result"]["accrued_interest"] == pytest.approx(40.0 * f, rel=REL)
    assert result["result"]["accrued_interest"] == pytest.approx(19.89071038251366, rel=1e-9)
    assert result["result"]["fraction_of_period_elapsed"] == pytest.approx(f, rel=REL)
    assert result["result"]["last_coupon_date"] == "2026-04-01"
    assert result["result"]["next_coupon_date"] == "2026-10-01"
    assert result["result"]["days_accrued"] == 91
    assert result["result"]["remaining_coupon_periods"] == 1


def test_accrued_interest_day_count_conventions():
    common = dict(
        face_value=1000,
        coupon_rate=0.08,
        settlement_date="2026-07-01",
        maturity_date="2026-10-01",
        coupons_per_year=2,
    )
    f_30 = accrued_interest(**common, day_count="30/360")["result"]
    assert f_30["fraction_of_period_elapsed"] == pytest.approx(90 / 180, rel=REL)
    assert f_30["accrued_interest"] == pytest.approx(20.0, rel=REL)

    f_365 = accrued_interest(**common, day_count="actual/365")["result"]
    assert f_365["fraction_of_period_elapsed"] == pytest.approx(91 / 182.5, rel=REL)
    assert f_365["accrued_interest"] == pytest.approx(40.0 * 91 / 182.5, rel=REL)

    f_360 = accrued_interest(**common, day_count="actual/360")["result"]
    assert f_360["fraction_of_period_elapsed"] == pytest.approx(91 / 180, rel=REL)
    assert f_360["accrued_interest"] == pytest.approx(40.0 * 91 / 180, rel=REL)


def test_accrued_interest_on_coupon_date_is_zero():
    result = accrued_interest(
        1000, 0.08, "2026-04-01", "2026-10-01", coupons_per_year=2, day_count="30/360"
    )["result"]
    assert result["accrued_interest"] == 0.0
    assert result["fraction_of_period_elapsed"] == 0.0
    assert result["last_coupon_date"] == "2026-04-01"
    assert result["next_coupon_date"] == "2026-10-01"


def test_30_360_us_february_rules():
    # Start on last day of February is treated as day 30 under US 30/360.
    result = accrued_interest(
        1000, 0.12, "2027-03-15", "2027-08-31", coupons_per_year=2, day_count="30/360"
    )["result"]
    assert result["last_coupon_date"] == "2027-02-28"
    # 30*(3-2) + (15-30) = 15 days out of 180.
    assert result["fraction_of_period_elapsed"] == pytest.approx(15 / 180, rel=REL)


def test_end_of_month_schedule_and_leap_year():
    result = accrued_interest(1000, 0.08, "2027-05-01", "2028-08-31", coupons_per_year=2)["result"]
    assert result["last_coupon_date"] == "2027-02-28"
    assert result["next_coupon_date"] == "2027-08-31"
    elapsed = (date(2027, 5, 1) - date(2027, 2, 28)).days
    period = (date(2027, 8, 31) - date(2027, 2, 28)).days
    assert result["fraction_of_period_elapsed"] == pytest.approx(elapsed / period, rel=REL)

    leap = accrued_interest(1000, 0.08, "2027-11-15", "2028-08-31", coupons_per_year=2)["result"]
    assert leap["last_coupon_date"] == "2027-08-31"
    assert leap["next_coupon_date"] == "2028-02-29"  # leap-year end of month


def test_accrued_interest_validation():
    with pytest.raises(InputValidationError):
        accrued_interest(1000, 0.08, "2026-10-01", "2026-10-01")
    with pytest.raises(InputValidationError):
        accrued_interest(1000, 0.08, "2027-01-01", "2026-10-01")
    with pytest.raises(InputValidationError):
        accrued_interest(1000, 0.08, "2026-13-01", "2027-10-01")
    with pytest.raises(InputValidationError):
        accrued_interest(1000, 0.08, "2026-07-01", "2026-10-01", coupons_per_year=5)
    with pytest.raises(InputValidationError):
        accrued_interest(1000, 0.08, "2026-07-01", "2026-10-01", day_count="actual/actual/isda")
    with pytest.raises(InputValidationError):
        accrued_interest(1000, -0.01, "2026-07-01", "2026-10-01")


# ---------------------------------------------------------------------------
# bond_price_on_date
# ---------------------------------------------------------------------------

def reference_dated_price(face, coupon_rate, settlement, maturity, ytm, m, day_count):
    last = date.fromisoformat(settlement)
    # Build schedule backwards from maturity exactly as documented.
    mat = date.fromisoformat(maturity)
    from financial_calculator.bond_dated import _add_months

    months = 12 // m
    dates = []
    cursor = mat
    while cursor > last:
        dates.append(cursor)
        cursor = _add_months(cursor, -months, False)
    last_coupon = cursor
    next_coupon = min(dates)
    if day_count == "actual/actual":
        fraction = (last - last_coupon).days / (next_coupon - last_coupon).days
    elif day_count == "30/360":
        from financial_calculator.bond_dated import _days_30_360_us

        fraction = _days_30_360_us(last_coupon, last) / (360.0 / m)
    elif day_count == "actual/365":
        fraction = (last - last_coupon).days / (365.0 / m)
    else:
        fraction = (last - last_coupon).days / (360.0 / m)
    y = ytm / m
    c = face * coupon_rate / m
    dirty = 0.0
    for index, _ in enumerate(sorted(dates), start=1):
        flow = c + (face if index == len(dates) else 0.0)
        dirty += flow / (1 + y) ** (index - fraction)
    accrued = c * fraction
    return dirty, dirty - accrued, accrued, fraction


def test_bond_price_on_date_reference(envelope_check):
    result = envelope_check(
        bond_price_on_date(1000, 0.08, "2026-07-01", "2028-10-01", 0.06, coupons_per_year=2),
        "bond_price_on_date",
    )
    dirty, clean, accrued, fraction = reference_dated_price(
        1000, 0.08, "2026-07-01", "2028-10-01", 0.06, 2, "actual/actual"
    )
    assert result["result"]["dirty_price"] == pytest.approx(dirty, rel=REL)
    assert result["result"]["clean_price"] == pytest.approx(clean, rel=REL)
    assert result["result"]["accrued_interest"] == pytest.approx(accrued, rel=REL)
    assert result["result"]["clean_price"] + result["result"]["accrued_interest"] == pytest.approx(
        result["result"]["dirty_price"], rel=REL
    )
    assert result["result"]["fraction_of_period_elapsed"] == pytest.approx(fraction, rel=REL)
    assert result["result"]["remaining_coupon_periods"] == 5
    assert result["result"]["last_coupon_date"] == "2026-04-01"
    assert result["result"]["next_coupon_date"] == "2026-10-01"


def test_bond_price_on_coupon_date_equals_standard_model():
    dated = bond_price_on_date(1000, 0.08, "2026-10-01", "2028-10-01", 0.06, coupons_per_year=2)
    standard = bond_price(1000, 0.08, 0.06, 2.0, coupons_per_year=2)
    assert dated["result"]["accrued_interest"] == 0.0
    assert dated["result"]["clean_price"] == pytest.approx(standard["result"]["price"], rel=1e-10)
    assert dated["result"]["dirty_price"] == pytest.approx(dated["result"]["clean_price"], rel=REL)


def test_bond_price_on_date_day_count_relations():
    args = (1000, 0.08, "2026-07-01", "2026-10-01", 0.04)
    prices = {
        dc: bond_price_on_date(*args, coupons_per_year=2, day_count=dc)["result"]
        for dc in DAY_COUNTS
    }
    for result in prices.values():
        f = result["fraction_of_period_elapsed"]
        # One remaining flow at maturity: dirty = 1040 / (1 + 0.04/2)^(1 - f).
        assert result["dirty_price"] == pytest.approx(1040 / 1.02 ** (1 - f), rel=1e-10)
        assert result["accrued_interest"] == pytest.approx(40.0 * f, rel=1e-10)
        assert result["clean_price"] == pytest.approx(result["dirty_price"] - result["accrued_interest"], rel=REL)
    assert prices["30/360"]["accrued_interest"] == pytest.approx(20.0, rel=REL)
    assert prices["actual/actual"]["accrued_interest"] == pytest.approx(40 * 91 / 183, rel=REL)
    # A higher elapsed fraction means both more accrued interest and a shorter discounting horizon.
    assert prices["30/360"]["clean_price"] < prices["actual/actual"]["clean_price"]


def test_bond_price_on_date_validation():
    with pytest.raises(InputValidationError):
        bond_price_on_date(1000, 0.08, "2026-07-01", "2026-07-01", 0.06)
    with pytest.raises(InputValidationError):
        bond_price_on_date(1000, 0.08, "2026-07-01", "2026-10-01", -2.0, coupons_per_year=2)
    with pytest.raises(InputValidationError):
        bond_price_on_date(1000, 0.08, "2026-07-01", "2026-10-01", 0.06, coupons_per_year=8)
    with pytest.raises(InputValidationError):
        bond_price_on_date(1000, 0.08, "2026-07-01", "2026-10-01", 0.06, day_count="act/act")


# ---------------------------------------------------------------------------
# bond_ytm_on_date
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("day_count", DAY_COUNTS)
def test_bond_ytm_on_date_roundtrip(day_count):
    price = bond_price_on_date(
        1000, 0.08, "2026-07-01", "2030-10-01", 0.0625, coupons_per_year=2, day_count=day_count
    )["result"]
    recovered = bond_ytm_on_date(
        price["clean_price"], 1000, 0.08, "2026-07-01", "2030-10-01", coupons_per_year=2, day_count=day_count
    )
    assert recovered["result"]["ytm"] == pytest.approx(0.0625, rel=1e-9)
    assert recovered["result"]["dirty_price"] == pytest.approx(price["dirty_price"], rel=1e-9)
    assert recovered["result"]["accrued_interest"] == pytest.approx(price["accrued_interest"], rel=REL)
    assert recovered["result"]["periodic_yield"] == pytest.approx(0.03125, rel=1e-9)
    assert recovered["result"]["ytm_annual_effective"] == pytest.approx(1.03125 ** 2 - 1, rel=1e-9)


def test_bond_ytm_on_date_coupon_date():
    recovered = bond_ytm_on_date(1000, 1000, 0.08, "2026-10-01", "2028-10-01", coupons_per_year=2)
    assert recovered["result"]["ytm"] == pytest.approx(0.08, rel=1e-9)
    assert recovered["result"]["accrued_interest"] == 0.0


def test_bond_ytm_on_date_validation():
    with pytest.raises(InputValidationError):
        bond_ytm_on_date(0, 1000, 0.08, "2026-07-01", "2030-10-01")
    with pytest.raises(InputValidationError):
        bond_ytm_on_date(-10, 1000, 0.08, "2026-07-01", "2030-10-01")
    with pytest.raises(InputValidationError):
        bond_ytm_on_date(1000, 1000, 0.08, "2030-10-01", "2026-07-01")


# ---------------------------------------------------------------------------
# Duration and convexity on dates
# ---------------------------------------------------------------------------

def test_duration_on_coupon_date_equals_standard_model():
    kwargs = dict(face_value=1000, coupon_rate=0.08, ytm=0.06, coupons_per_year=2)
    assert macaulay_duration_on_date(
        settlement_date="2026-10-01", maturity_date="2028-10-01", **kwargs
    )["result"]["macaulay_duration_years"] == pytest.approx(
        macaulay_duration(1000, 0.08, 0.06, 2.0, coupons_per_year=2)["result"]["macaulay_duration_years"],
        rel=1e-10,
    )
    assert modified_duration_on_date(
        settlement_date="2026-10-01", maturity_date="2028-10-01", **kwargs
    )["result"]["modified_duration_years"] == pytest.approx(
        modified_duration(1000, 0.08, 0.06, 2.0, coupons_per_year=2)["result"]["modified_duration_years"],
        rel=1e-10,
    )
    assert convexity_on_date(
        settlement_date="2026-10-01", maturity_date="2028-10-01", **kwargs
    )["result"]["convexity"] == pytest.approx(
        convexity(1000, 0.08, 0.06, 2.0, coupons_per_year=2)["result"]["convexity"], rel=1e-10
    )


def test_zero_coupon_fractional_maturity_duration():
    settlement = date(2026, 7, 1)
    maturity = date(2027, 10, 1)  # m = 2 -> next coupon date is maturity (one flow)
    # Schedule: last coupon 2026-04-01, next 2026-10-01; maturity is two periods after the next coupon.
    fraction = (settlement - date(2026, 4, 1)).days / (date(2026, 10, 1) - date(2026, 4, 1)).days
    t_to_maturity = 3 - fraction  # 2026-10-01 (k=1), 2027-04-01 (k=2), 2027-10-01 (k=3)
    result = macaulay_duration_on_date(
        1000, 0.0, 0.06, "2026-07-01", "2027-10-01", coupons_per_year=2
    )["result"]
    assert result["macaulay_duration_periods"] == pytest.approx(t_to_maturity, rel=1e-9)
    assert result["macaulay_duration_years"] == pytest.approx(t_to_maturity / 2, rel=1e-9)
    modified = modified_duration_on_date(
        1000, 0.0, 0.06, "2026-07-01", "2027-10-01", coupons_per_year=2
    )["result"]
    assert modified["modified_duration_years"] == pytest.approx((t_to_maturity / 2) / 1.03, rel=1e-9)


def test_dated_duration_matches_price_finite_difference():
    args = dict(face_value=1000, coupon_rate=0.08, settlement_date="2026-07-01", maturity_date="2030-10-01", coupons_per_year=2)
    ytm = 0.0625
    h = 1e-4
    p0 = bond_price_on_date(ytm=ytm, **args)["result"]["dirty_price"]
    up = bond_price_on_date(ytm=ytm + h, **args)["result"]["dirty_price"]
    down = bond_price_on_date(ytm=ytm - h, **args)["result"]["dirty_price"]
    numeric_modified = -(up - down) / (2 * h * p0)
    numeric_convexity = (up + down - 2 * p0) / (h * h * p0)
    analytic_modified = modified_duration_on_date(ytm=ytm, **args)["result"]["modified_duration_years"]
    analytic_convexity = convexity_on_date(ytm=ytm, **args)["result"]["convexity"]
    assert analytic_modified == pytest.approx(numeric_modified, rel=1e-5)
    assert analytic_convexity == pytest.approx(numeric_convexity, rel=1e-4)


def test_dated_duration_validation():
    with pytest.raises(InputValidationError):
        macaulay_duration_on_date(1000, 0.08, 0.06, "2026-07-01", "2026-07-01")
    with pytest.raises(InputValidationError):
        convexity_on_date(1000, 0.08, -2.0, "2026-07-01", "2030-10-01", coupons_per_year=2)


# ---------------------------------------------------------------------------
# Registry integration
# ---------------------------------------------------------------------------

def test_registry_dispatch_and_percent_conversion_for_dated_bonds():
    decimal = Calculator.calculate(
        "bond_price_on_date",
        {
            "face_value": 1000,
            "coupon_rate": 0.08,
            "settlement_date": "2026-07-01",
            "maturity_date": "2028-10-01",
            "ytm": 0.06,
            "coupons_per_year": 2,
        },
    )
    percent = Calculator.calculate(
        "bond_price_on_date",
        {
            "face_value": 1000,
            "coupon_rate": 8,
            "settlement_date": "2026-07-01",
            "maturity_date": "2028-10-01",
            "ytm": 6,
            "coupons_per_year": 2,
        },
        rate_unit="percent",
    )
    assert percent["result"]["clean_price"] == pytest.approx(decimal["result"]["clean_price"], rel=1e-12)
    assert percent["inputs"]["coupon_rate"] == pytest.approx(0.08)
    assert percent["inputs"]["ytm"] == pytest.approx(0.06)
    assert percent["inputs"]["settlement_date"] == "2026-07-01"
