"""Fixed-coupon bond valuation: price, YTM, current yield, duration, convexity.

Scope and conventions
---------------------
This module implements the standard fixed-coupon bond model priced
exactly on a coupon date:

* the bond pays a fixed coupon ``coupons_per_year`` times per year;
* the next coupon is exactly one coupon period away and there are an
  integer number of coupon periods remaining;
* ``ytm`` is quoted as a nominal annual decimal rate and converted to a
  periodic yield y = ytm / coupons_per_year (bond-market convention);
  the effective annual yield is (1 + y)^m - 1;
* because pricing is on a coupon date, accrued interest is zero and the
  clean price equals the dirty price.

Date-based settlement, accrued interest between coupon dates, day-count
conventions and fractional coupon periods are implemented separately in
``bond_dated.py`` (functions ``accrued_interest``, ``bond_price_on_date``,
``bond_ytm_on_date`` and the ``*_on_date`` duration/convexity functions).
"""
from __future__ import annotations

from .core import (
    ConvergenceError,
    InputValidationError,
    as_int,
    as_number,
    clean_float,
    make_result,
    require_nonnegative,
    require_positive,
    require_rate,
    safe_pow,
)

_F_PRICE = "P = sum_{t=1}^{N} C / (1 + y)^t + F / (1 + y)^N, C = F * c / m, y = ytm / m, N = years * m"
_A_PRICE = [
    "Standard fixed-coupon bond priced exactly on a coupon date with an integer number of remaining coupon periods.",
    "coupon_rate and ytm are nominal annual decimals; the periodic coupon is F * coupon_rate / m and the periodic yield is ytm / m.",
    "Because pricing is on a coupon date, accrued interest is zero and clean price = dirty price = price.",
    "For settlement between coupon dates, accrued interest, clean/dirty pricing and day-count conventions use the settlement-date functions in bond_dated.py (bond_price_on_date, accrued_interest, etc.).",
    "No taxes, credit risk, embedded options, sinking funds or default are modelled; cash flows are assumed certain.",
]

_F_YTM = "Solve P = sum_{t=1}^{N} C / (1 + y)^t + F / (1 + y)^N for the periodic yield y; YTM = y * m"
_A_YTM = [
    "price is the clean price on a coupon date (accrued interest is zero in this model).",
    "For positive cash flows the price is strictly decreasing in the periodic yield, so the root is unique and is found by bracketing plus bisection.",
    "ytm is the nominal annual yield y * m; ytm_annual_effective = (1 + y)^m - 1 is also reported.",
    "Coupon payments are assumed to be reinvested at the yield to maturity.",
    "For a price quoted at settlement between coupon dates, use bond_ytm_on_date, which nets accrued interest from the clean price before solving.",
]

_F_CURRENT_YIELD = "Current yield = (F * coupon_rate) / price"
_A_CURRENT_YIELD = [
    "Annual coupon is face_value * coupon_rate; price is the bond's clean price on a coupon date.",
    "Current yield ignores capital gains or losses to maturity and the time value of money.",
]

_F_MACAULAY = "D_mac(periods) = sum_{t=1}^{N} t * PV(CF_t) / P; D_mac(years) = D_mac(periods) / m"
_A_MACAULAY = [
    "Macaulay duration is the PV-weighted average time to cash flows, expressed in coupon periods and in years.",
    "coupon_rate and ytm are nominal annual decimals; y = ytm / m; N = years * m; P is the price at that yield.",
    "Assumes a flat yield curve and a parallel shift for interpretation as interest-rate sensitivity.",
]

_F_MODIFIED = "D_mod = D_mac(years) / (1 + y), where y = ytm / m"
_A_MODIFIED = [
    "Modified duration estimates the percentage price change for a 1-unit (100 percentage point) parallel shift in the periodic yield: dP/P ~ -D_mod * dy.",
    "For a 1 basis point change use dP/P ~ -D_mod * 0.0001 (with y expressed per period).",
    "coupon_rate and ytm are nominal annual decimals; y = ytm / m; N = years * m.",
    "Assumes a flat yield curve and small parallel yield changes; convexity improves the estimate for larger changes.",
]

_F_CONVEXITY = "C = [sum_{t=1}^{N} t*(t+1)*CF_t / (1 + y)^(t+2)] / P / m^2"
_A_CONVEXITY = [
    "Convexity is annualised (units of years squared) by dividing the period convexity by m^2.",
    "coupon_rate and ytm are nominal annual decimals; y = ytm / m; N = years * m; P is the price at that yield.",
    "Together with modified duration: dP/P ~ -D_mod * dy + 0.5 * C * dy^2 for a parallel shift dy in the periodic yield.",
    "Assumes a flat yield curve and no embedded options.",
]


def _bond_structure(face_value, coupon_rate, years_to_maturity, coupons_per_year):
    face = require_positive("face_value", face_value)
    coupon = require_nonnegative("coupon_rate", coupon_rate)
    m = as_int("coupons_per_year", coupons_per_year, minimum=1)
    years = require_positive("years_to_maturity", years_to_maturity)
    periods_float = years * m
    n = int(round(periods_float))
    if n < 1 or abs(periods_float - n) > 1e-9:
        raise InputValidationError(
            "years_to_maturity * coupons_per_year must be a positive integer number of coupon periods "
            f"(got {periods_float}). Fractional periods (pricing between coupon dates) are not supported "
            "by the standard coupon-date model.",
            hint="For example, 2.5 years with semiannual coupons is 5 periods; 2.25 years is not a coupon date.",
        )
    coupon_payment = face * coupon / m
    flows = [coupon_payment] * n
    flows[-1] += face
    return face, coupon, m, years, n, coupon_payment, flows


def _periodic_yield(ytm, m):
    ytm_value = as_number("ytm", ytm)
    y = ytm_value / m
    if y <= -1.0:
        raise InputValidationError(
            f"Periodic yield (ytm / coupons_per_year) must be greater than -1, got {y}.",
            hint="ytm is a nominal annual decimal rate; the periodic yield is ytm / coupons_per_year.",
        )
    return ytm_value, y


def _price_from_flows(flows, y):
    total = 0.0
    for t, flow in enumerate(flows, start=1):
        total += flow / safe_pow(1.0 + y, t, context="bond pricing")
    return total


def _analytics(face, coupon, m, y, n):
    coupon_payment = face * coupon / m
    price = 0.0
    weighted_time = 0.0
    convexity_sum = 0.0
    for t in range(1, n + 1):
        flow = coupon_payment + (face if t == n else 0.0)
        discount = safe_pow(1.0 + y, t, context="bond analytics")
        pv = flow / discount
        price += pv
        weighted_time += t * pv
        convexity_sum += t * (t + 1) * flow / safe_pow(1.0 + y, t + 2, context="bond convexity")
    mac_periods = weighted_time / price
    mac_years = mac_periods / m
    modified_years = mac_years / (1.0 + y)
    convexity = convexity_sum / price / (m * m)
    return price, mac_periods, mac_years, modified_years, convexity


def bond_price(face_value, coupon_rate, ytm, years_to_maturity, coupons_per_year=1):
    """Price of a fixed-coupon bond on a coupon date."""
    face, coupon, m, years, n, coupon_payment, flows = _bond_structure(
        face_value, coupon_rate, years_to_maturity, coupons_per_year
    )
    ytm_value, y = _periodic_yield(ytm, m)
    price = _price_from_flows(flows, y)
    return make_result(
        "bond_price",
        {
            "face_value": face,
            "coupon_rate": coupon,
            "ytm": ytm_value,
            "years_to_maturity": years,
            "coupons_per_year": m,
        },
        {
            "price": clean_float(price),
            "clean_price": clean_float(price),
            "dirty_price": clean_float(price),
            "accrued_interest": 0.0,
            "coupon_payment": coupon_payment,
            "annual_coupon": face * coupon,
            "periodic_yield": y,
            "number_of_periods": n,
        },
        {
            "price": "currency",
            "clean_price": "currency",
            "dirty_price": "currency",
            "accrued_interest": "currency",
            "coupon_payment": "currency per period",
            "annual_coupon": "currency per year",
            "periodic_yield": "decimal per period",
            "number_of_periods": "count",
        },
        _F_PRICE,
        _A_PRICE,
    )


def bond_ytm(price, face_value, coupon_rate, years_to_maturity, coupons_per_year=1):
    """Yield to maturity of a fixed-coupon bond priced on a coupon date."""
    target = require_positive("price", price)
    face, coupon, m, years, n, coupon_payment, flows = _bond_structure(
        face_value, coupon_rate, years_to_maturity, coupons_per_year
    )

    def price_at(y):
        return _price_from_flows(flows, y)

    # Price is strictly decreasing in y for positive cash flows.
    hi = 1.0
    for _ in range(200):
        if price_at(hi) <= target:
            break
        hi *= 2.0
    else:
        raise ConvergenceError(
            "Could not bracket the yield to maturity: price is below the price attainable at very high yields."
        )

    delta = 0.5
    lo = -1.0 + delta
    while price_at(lo) < target:
        delta /= 2.0
        lo = -1.0 + delta
        if delta < 1e-15:
            raise ConvergenceError(
                "Could not bracket the yield to maturity: price is too high to be attained within float precision near a -100% periodic yield."
            )

    for _ in range(300):
        mid = 0.5 * (lo + hi)
        if mid <= lo or mid >= hi:
            break
        value = price_at(mid)
        if value > target:
            lo = mid
        else:
            hi = mid
        if hi - lo <= 1e-15 * max(1.0, abs(mid)):
            break
    y = 0.5 * (lo + hi)
    ytm_value = y * m
    effective = safe_pow(1.0 + y, m, context="effective annual yield") - 1.0
    return make_result(
        "bond_ytm",
        {
            "price": target,
            "face_value": face,
            "coupon_rate": coupon,
            "years_to_maturity": years,
            "coupons_per_year": m,
        },
        {
            "ytm": clean_float(ytm_value),
            "ytm_annual_effective": clean_float(effective),
            "periodic_yield": y,
            "coupon_payment": coupon_payment,
            "number_of_periods": n,
        },
        {
            "ytm": "decimal (nominal annual, compounded coupons_per_year times per year)",
            "ytm_annual_effective": "decimal (effective annual)",
            "periodic_yield": "decimal per period",
            "coupon_payment": "currency per period",
            "number_of_periods": "count",
        },
        _F_YTM,
        _A_YTM,
    )


def current_yield(face_value, coupon_rate, price):
    """Annual coupon divided by price."""
    face = require_positive("face_value", face_value)
    coupon = require_nonnegative("coupon_rate", coupon_rate)
    price_value = require_positive("price", price)
    value = face * coupon / price_value
    return make_result(
        "current_yield",
        {"face_value": face, "coupon_rate": coupon, "price": price_value},
        {"current_yield": clean_float(value), "annual_coupon": face * coupon},
        {"current_yield": "decimal (annual)", "annual_coupon": "currency per year"},
        _F_CURRENT_YIELD,
        _A_CURRENT_YIELD,
    )


def macaulay_duration(face_value, coupon_rate, ytm, years_to_maturity, coupons_per_year=1):
    """Macaulay duration in coupon periods and years."""
    face, coupon, m, years, n, _, _ = _bond_structure(
        face_value, coupon_rate, years_to_maturity, coupons_per_year
    )
    ytm_value, y = _periodic_yield(ytm, m)
    price, mac_periods, mac_years, _, _ = _analytics(face, coupon, m, y, n)
    return make_result(
        "macaulay_duration",
        {
            "face_value": face,
            "coupon_rate": coupon,
            "ytm": ytm_value,
            "years_to_maturity": years,
            "coupons_per_year": m,
        },
        {
            "macaulay_duration_years": clean_float(mac_years),
            "macaulay_duration_periods": clean_float(mac_periods),
            "price": clean_float(price),
        },
        {
            "macaulay_duration_years": "years",
            "macaulay_duration_periods": "coupon periods",
            "price": "currency",
        },
        _F_MACAULAY,
        _A_MACAULAY,
    )


def modified_duration(face_value, coupon_rate, ytm, years_to_maturity, coupons_per_year=1):
    """Modified duration in years."""
    face, coupon, m, years, n, _, _ = _bond_structure(
        face_value, coupon_rate, years_to_maturity, coupons_per_year
    )
    ytm_value, y = _periodic_yield(ytm, m)
    price, mac_periods, mac_years, modified_years, _ = _analytics(face, coupon, m, y, n)
    return make_result(
        "modified_duration",
        {
            "face_value": face,
            "coupon_rate": coupon,
            "ytm": ytm_value,
            "years_to_maturity": years,
            "coupons_per_year": m,
        },
        {
            "modified_duration_years": clean_float(modified_years),
            "macaulay_duration_years": clean_float(mac_years),
            "price": clean_float(price),
        },
        {
            "modified_duration_years": "years",
            "macaulay_duration_years": "years",
            "price": "currency",
        },
        _F_MODIFIED,
        _A_MODIFIED,
    )


def convexity(face_value, coupon_rate, ytm, years_to_maturity, coupons_per_year=1):
    """Annualised convexity of a fixed-coupon bond."""
    face, coupon, m, years, n, _, _ = _bond_structure(
        face_value, coupon_rate, years_to_maturity, coupons_per_year
    )
    ytm_value, y = _periodic_yield(ytm, m)
    price, _, _, modified_years, convexity_value = _analytics(face, coupon, m, y, n)
    return make_result(
        "convexity",
        {
            "face_value": face,
            "coupon_rate": coupon,
            "ytm": ytm_value,
            "years_to_maturity": years,
            "coupons_per_year": m,
        },
        {
            "convexity": clean_float(convexity_value),
            "modified_duration_years": clean_float(modified_years),
            "price": clean_float(price),
        },
        {
            "convexity": "years^2",
            "modified_duration_years": "years",
            "price": "currency",
        },
        _F_CONVEXITY,
        _A_CONVEXITY,
    )


def _bond_parameters():
    return {
        "face_value": {"type": "number", "kind": "money", "required": True, "unit": "currency", "description": "Par (face) value of the bond."},
        "coupon_rate": {"type": "number", "kind": "rate", "required": True, "unit": "decimal (nominal annual)", "description": "Annual coupon rate; periodic coupon = face_value * coupon_rate / coupons_per_year."},
        "ytm": {"type": "number", "kind": "rate", "required": True, "unit": "decimal (nominal annual)", "description": "Yield to maturity quoted as a nominal annual rate compounded coupons_per_year times per year."},
        "years_to_maturity": {"type": "number", "kind": "time", "required": True, "unit": "years", "description": "Time to maturity; must equal an integer number of coupon periods (years * coupons_per_year)."},
        "coupons_per_year": {"type": "integer", "kind": "frequency", "required": False, "default": 1, "unit": "coupons per year", "description": "Coupon payments per year (also the compounding frequency of ytm)."},
    }


_BOND_RATE_CONVENTION = (
    "coupon_rate and ytm are nominal annual decimals compounded coupons_per_year times per year; "
    "periodic coupon = face_value * coupon_rate / m, periodic yield = ytm / m, "
    "effective annual yield = (1 + ytm / m)^m - 1."
)

_BOND_OUTPUTS_COMMON = {
    "price": {"unit": "currency", "description": "Bond price on a coupon date."},
}

SPECS = {
    "bond_price": {
        "name": "bond_price",
        "category": "bond_valuation",
        "title": "Bond Price",
        "description": "Price of a fixed-coupon bond on a coupon date from its yield to maturity.",
        "formula": _F_PRICE,
        "rate_convention": _BOND_RATE_CONVENTION,
        "parameters": _bond_parameters(),
        "outputs": {
            "price": {"unit": "currency", "description": "Price on a coupon date."},
            "clean_price": {"unit": "currency", "description": "Clean price; equals price because accrued interest is zero."},
            "dirty_price": {"unit": "currency", "description": "Dirty price; equals price because accrued interest is zero."},
            "accrued_interest": {"unit": "currency", "description": "Always 0 on a coupon date."},
            "coupon_payment": {"unit": "currency per period", "description": "Coupon paid each period."},
            "annual_coupon": {"unit": "currency per year", "description": "face_value * coupon_rate."},
            "periodic_yield": {"unit": "decimal per period", "description": "ytm / coupons_per_year."},
            "number_of_periods": {"unit": "count", "description": "Remaining coupon periods."},
        },
        "assumptions": _A_PRICE,
        "primary_output": "price",
    },
    "bond_ytm": {
        "name": "bond_ytm",
        "category": "bond_valuation",
        "title": "Yield to Maturity",
        "description": "Yield to maturity of a fixed-coupon bond from its coupon-date price.",
        "formula": _F_YTM,
        "rate_convention": _BOND_RATE_CONVENTION,
        "parameters": {
            "price": {"type": "number", "kind": "money", "required": True, "unit": "currency", "description": "Clean price on a coupon date (> 0)."},
            "face_value": {"type": "number", "kind": "money", "required": True, "unit": "currency", "description": "Par (face) value of the bond."},
            "coupon_rate": {"type": "number", "kind": "rate", "required": True, "unit": "decimal (nominal annual)", "description": "Annual coupon rate."},
            "years_to_maturity": {"type": "number", "kind": "time", "required": True, "unit": "years", "description": "Time to maturity; must equal an integer number of coupon periods."},
            "coupons_per_year": {"type": "integer", "kind": "frequency", "required": False, "default": 1, "unit": "coupons per year", "description": "Coupon payments per year."},
        },
        "outputs": {
            "ytm": {"unit": "decimal (nominal annual)", "description": "Yield to maturity, nominal annual with coupons_per_year compounding."},
            "ytm_annual_effective": {"unit": "decimal (effective annual)", "description": "(1 + periodic_yield)^m - 1."},
            "periodic_yield": {"unit": "decimal per period", "description": "ytm / coupons_per_year."},
            "coupon_payment": {"unit": "currency per period", "description": "Coupon paid each period."},
            "number_of_periods": {"unit": "count", "description": "Remaining coupon periods."},
        },
        "assumptions": _A_YTM,
        "primary_output": "ytm",
    },
    "current_yield": {
        "name": "current_yield",
        "category": "bond_valuation",
        "title": "Current Yield",
        "description": "Annual coupon divided by the bond price.",
        "formula": _F_CURRENT_YIELD,
        "rate_convention": "coupon_rate is a nominal annual decimal; result is an annual decimal.",
        "parameters": {
            "face_value": {"type": "number", "kind": "money", "required": True, "unit": "currency", "description": "Par (face) value of the bond."},
            "coupon_rate": {"type": "number", "kind": "rate", "required": True, "unit": "decimal (nominal annual)", "description": "Annual coupon rate."},
            "price": {"type": "number", "kind": "money", "required": True, "unit": "currency", "description": "Clean price on a coupon date (> 0)."},
        },
        "outputs": {
            "current_yield": {"unit": "decimal (annual)", "description": "Annual coupon / price."},
            "annual_coupon": {"unit": "currency per year", "description": "face_value * coupon_rate."},
        },
        "assumptions": _A_CURRENT_YIELD,
        "primary_output": "current_yield",
    },
    "macaulay_duration": {
        "name": "macaulay_duration",
        "category": "bond_valuation",
        "title": "Macaulay Duration",
        "description": "PV-weighted average time to the bond's cash flows.",
        "formula": _F_MACAULAY,
        "rate_convention": _BOND_RATE_CONVENTION,
        "parameters": _bond_parameters(),
        "outputs": {
            "macaulay_duration_years": {"unit": "years", "description": "Macaulay duration in years."},
            "macaulay_duration_periods": {"unit": "coupon periods", "description": "Macaulay duration in coupon periods."},
            "price": {"unit": "currency", "description": "Bond price at the given yield."},
        },
        "assumptions": _A_MACAULAY,
        "primary_output": "macaulay_duration_years",
    },
    "modified_duration": {
        "name": "modified_duration",
        "category": "bond_valuation",
        "title": "Modified Duration",
        "description": "Price sensitivity to a change in the periodic yield.",
        "formula": _F_MODIFIED,
        "rate_convention": _BOND_RATE_CONVENTION,
        "parameters": _bond_parameters(),
        "outputs": {
            "modified_duration_years": {"unit": "years", "description": "Modified duration."},
            "macaulay_duration_years": {"unit": "years", "description": "Macaulay duration in years."},
            "price": {"unit": "currency", "description": "Bond price at the given yield."},
        },
        "assumptions": _A_MODIFIED,
        "primary_output": "modified_duration_years",
    },
    "convexity": {
        "name": "convexity",
        "category": "bond_valuation",
        "title": "Convexity",
        "description": "Second-order price sensitivity to changes in the periodic yield.",
        "formula": _F_CONVEXITY,
        "rate_convention": _BOND_RATE_CONVENTION,
        "parameters": _bond_parameters(),
        "outputs": {
            "convexity": {"unit": "years^2", "description": "Annualised convexity."},
            "modified_duration_years": {"unit": "years", "description": "Modified duration."},
            "price": {"unit": "currency", "description": "Bond price at the given yield."},
        },
        "assumptions": _A_CONVEXITY,
        "primary_output": "convexity",
    },
}
