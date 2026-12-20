"""Date-based fixed-coupon bond calculations.

This module extends the coupon-date bond model in ``bond.py`` to settlement
dates between coupon dates. It covers:

* date-based settlement between coupon dates (fractional coupon periods);
* accrued interest and clean versus dirty pricing;
* four explicit day-count conventions;
* yield to maturity, Macaulay duration, modified duration and convexity
  under the same conventions.

Conventions
-----------
Coupon schedule
    Generated backwards from ``maturity_date`` in steps of ``12 // m`` months,
    where ``m = coupons_per_year`` must divide 12 (1, 2, 3, 4, 6 or 12). If
    ``maturity_date`` is the last calendar day of its month, every coupon date
    is the last day of its month; otherwise the maturity day of month is
    clipped to the length of each target month (for example 31 -> 30 or 28/29).

Settlement
    ``settlement_date`` is the date the bond is priced. If it is a coupon date,
    the previous coupon date equals settlement, accrued interest is zero and
    the next coupon is one period later. Otherwise the previous coupon is the
    most recent scheduled date strictly before settlement.

Day-count conventions (fraction f of the current coupon period elapsed)
    ``actual/actual``  actual days from previous coupon to settlement divided by
                       the actual days in the current coupon period (ICMA).
    ``30/360``         30/360 US (SIFMA bond basis) days divided by 360 / m.
    ``actual/365``     actual days elapsed divided by 365 / m.
    ``actual/360``     actual days elapsed divided by 360 / m.

Pricing
    Accrued interest = coupon_payment * f, where coupon_payment =
    face_value * coupon_rate / m. Cash flows are discounted with compound
    fractional exponents: dirty price = sum_k CF_k / (1 + y)^(k - f) for
    k = 1..N remaining coupons with y = ytm / m. Clean price = dirty price -
    accrued interest. ``ytm`` is a nominal annual decimal compounded
    ``coupons_per_year`` times per year.

Analytics
    Macaulay duration in periods is the PV-weighted average t_k = k - f;
    duration in years divides by m. Modified duration = Macaulay years / (1+y).
    Annualised convexity divides the period convexity by m^2.
"""
from __future__ import annotations

from calendar import monthrange
from datetime import date

from .core import (
    ConvergenceError,
    InputValidationError,
    as_choice,
    as_int,
    as_number,
    clean_float,
    make_result,
    require_nonnegative,
    require_positive,
    safe_pow,
)

DAY_COUNTS = ("actual/actual", "30/360", "actual/365", "actual/360")
_ALLOWED_FREQUENCIES = (1, 2, 3, 4, 6, 12)

_F_ACCRUED = "Accrued interest = coupon_payment * f, coupon_payment = F * c / m, f = day-count fraction of the coupon period elapsed"
_A_ACCRUED = [
    "Coupon schedule is generated backwards from maturity_date every 12/m months; end-of-month maturities keep end-of-month coupons.",
    "Actual/actual: f = actual days from last coupon to settlement / actual days in the current coupon period (ICMA).",
    "30/360: f = 30/360 US (SIFMA bond basis) days / (360 / m); actual/365: actual days / (365 / m); actual/360: actual days / (360 / m).",
    "When settlement_date is a coupon date, accrued interest is zero.",
    "coupon_rate is a nominal annual decimal; coupon_payment = face_value * coupon_rate / coupons_per_year.",
]

_F_PRICE_DATE = "Dirty = sum_{k=1}^{N} CF_k / (1 + y)^(k - f), y = ytm / m; Clean = Dirty - Accrued, Accrued = C * f"
_A_PRICE_DATE = [
    "Coupon schedule is generated backwards from maturity_date every 12/m months with end-of-month preservation; m = coupons_per_year in {1,2,3,4,6,12}.",
    "f is the day-count fraction of the current coupon period elapsed (see day_count); k runs over remaining coupons with t_1 = 1 - f.",
    "Fractional periods are discounted with compound exponents (true yield), not simple interest.",
    "coupon_rate and ytm are nominal annual decimals compounded coupons_per_year times per year; periodic yield y = ytm / m.",
    "clean_price = dirty_price - accrued_interest; accrued_interest = 0 on a coupon date.",
    "No taxes, credit risk, embedded options or default are modelled.",
]

_F_YTM_DATE = "Solve Clean + Accrued = sum_{k=1}^{N} CF_k / (1 + y)^(k - f) for y; YTM = y * m"
_A_YTM_DATE = [
    "Accrued interest is computed from the coupon schedule, settlement_date and day_count conventions before solving.",
    "For positive cash flows dirty price is strictly decreasing in the periodic yield, so the root is unique (bracketing + bisection).",
    "ytm is the nominal annual yield y * m; ytm_annual_effective = (1 + y)^m - 1.",
    "Fractional periods use compound exponents; no day-count adjustment is applied to the discount exponent beyond f.",
    "Coupons are assumed reinvested at the yield to maturity.",
]

_F_MAC_DATE = "D_mac(periods) = sum_{k=1}^{N} t_k * PV(CF_k) / Dirty, t_k = k - f; D_mac(years) = D_mac(periods) / m"
_A_MAC_DATE = [
    "Duration uses fractional exponents t_k = k - f from the settlement date under the chosen day_count convention.",
    "coupon_rate and ytm are nominal annual decimals; y = ytm / m; m = coupons_per_year; Dirty is the dirty price at that yield.",
    "Assumes a flat yield curve and a parallel shift for interpretation as interest-rate sensitivity.",
]

_F_MOD_DATE = "D_mod = D_mac(years) / (1 + y), y = ytm / m"
_A_MOD_DATE = [
    "Modified duration estimates the percentage dirty-price change for a small parallel shift in the nominal yield: dP/P ~ -D_mod * dytm.",
    "Duration uses fractional exponents t_k = k - f from the settlement date under the chosen day_count convention.",
    "coupon_rate and ytm are nominal annual decimals; y = ytm / m; m = coupons_per_year.",
    "Assumes a flat yield curve and no embedded options; convexity improves the estimate for larger shifts.",
]

_F_CONV_DATE = "C = [sum_{k=1}^{N} t_k*(t_k+1)*CF_k / (1 + y)^(t_k+2)] / Dirty / m^2, t_k = k - f"
_A_CONV_DATE = [
    "Convexity is annualised (years squared) by dividing the period convexity by m^2.",
    "Fractional exponents t_k = k - f follow from the settlement date and day_count convention.",
    "coupon_rate and ytm are nominal annual decimals; y = ytm / m; Dirty is the dirty price at that yield.",
    "Together with modified duration: dP/P ~ -D_mod * dytm + 0.5 * C * dytm^2 for a parallel shift dytm in the nominal yield.",
]


# ---------------------------------------------------------------------------
# Calendar and day-count helpers
# ---------------------------------------------------------------------------

def _parse_date(name, value):
    if not isinstance(value, str):
        raise InputValidationError(
            f"Parameter '{name}' must be an ISO date string 'YYYY-MM-DD', got {type(value).__name__}."
        )
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise InputValidationError(
            f"Parameter '{name}' must be a valid ISO date 'YYYY-MM-DD', got {value!r}."
        ) from exc


def _add_months(anchor, months_delta, end_of_month):
    total = anchor.year * 12 + (anchor.month - 1) + months_delta
    year, month_index = divmod(total, 12)
    month = month_index + 1
    last_day = monthrange(year, month)[1]
    day = last_day if end_of_month else min(anchor.day, last_day)
    return date(year, month, day)


def _is_last_day_of_february(value):
    return value.month == 2 and value.day == monthrange(value.year, 2)[1]


def _days_30_360_us(start, end):
    """30/360 US (SIFMA bond basis) day count between two dates."""
    day1, day2 = start.day, end.day
    if _is_last_day_of_february(start) and _is_last_day_of_february(end):
        day2 = 30
    if _is_last_day_of_february(start):
        day1 = 30
    if day2 == 31 and day1 in (30, 31):
        day2 = 30
    if day1 == 31:
        day1 = 30
    return 360 * (end.year - start.year) + 30 * (end.month - start.month) + (day2 - day1)


def _coupon_schedule(settlement, maturity, m):
    """Return (last_coupon, next_coupon, ascending payment dates after settlement)."""
    months = 12 // m
    end_of_month = maturity.day == monthrange(maturity.year, maturity.month)[1]
    descending = [maturity]
    cursor = maturity
    last_coupon = None
    for _ in range(20000):
        previous = _add_months(cursor, -months, end_of_month)
        if previous <= settlement:
            last_coupon = previous
            break
        descending.append(previous)
        cursor = previous
    if last_coupon is None:
        raise InputValidationError(
            "Coupon schedule exceeds 20000 periods; check settlement_date and maturity_date.",
            details={"settlement_date": settlement.isoformat(), "maturity_date": maturity.isoformat()},
        )
    payment_dates = list(reversed(descending))
    return last_coupon, payment_dates[0], payment_dates


def _elapsed_fraction(last_coupon, next_coupon, settlement, m, day_count):
    actual_days = (settlement - last_coupon).days
    if day_count == "actual/actual":
        period_days = (next_coupon - last_coupon).days
        return actual_days / period_days, actual_days
    if day_count == "30/360":
        return _days_30_360_us(last_coupon, settlement) / (360.0 / m), actual_days
    if day_count == "actual/365":
        return actual_days / (365.0 / m), actual_days
    return actual_days / (360.0 / m), actual_days


def _validate_common(face_value, coupon_rate, settlement_date, maturity_date, coupons_per_year, day_count):
    face = require_positive("face_value", face_value)
    coupon = require_nonnegative("coupon_rate", coupon_rate)
    m = as_int("coupons_per_year", coupons_per_year, minimum=1)
    if m not in _ALLOWED_FREQUENCIES:
        raise InputValidationError(
            f"coupons_per_year must divide 12 evenly: allowed values are {list(_ALLOWED_FREQUENCIES)}, got {m}.",
            hint="Calendar coupon schedules are only defined for frequencies of 1, 2, 3, 4, 6 or 12 payments per year.",
        )
    settlement = _parse_date("settlement_date", settlement_date)
    maturity = _parse_date("maturity_date", maturity_date)
    if settlement >= maturity:
        raise InputValidationError(
            "settlement_date must be strictly earlier than maturity_date.",
            details={"settlement_date": settlement.isoformat(), "maturity_date": maturity.isoformat()},
        )
    day_count_value = as_choice("day_count", day_count, DAY_COUNTS)
    last_coupon, next_coupon, payment_dates = _coupon_schedule(settlement, maturity, m)
    fraction, actual_days = _elapsed_fraction(last_coupon, next_coupon, settlement, m, day_count_value)
    coupon_payment = face * coupon / m
    accrued = coupon_payment * fraction
    return {
        "face": face,
        "coupon": coupon,
        "m": m,
        "settlement": settlement,
        "maturity": maturity,
        "day_count": day_count_value,
        "last_coupon": last_coupon,
        "next_coupon": next_coupon,
        "payment_dates": payment_dates,
        "fraction": fraction,
        "actual_days": actual_days,
        "coupon_payment": coupon_payment,
        "accrued": accrued,
    }


def _periodic_yield(ytm, m):
    value = as_number("ytm", ytm)
    y = value / m
    if y <= -1.0:
        raise InputValidationError(
            f"Periodic yield (ytm / coupons_per_year) must be greater than -1, got {y}."
        )
    return value, y


def _cash_flows(structure):
    flows = []
    count = len(structure["payment_dates"])
    for index in range(count):
        flow = structure["coupon_payment"] + (structure["face"] if index == count - 1 else 0.0)
        flows.append((index + 1 - structure["fraction"], flow))
    return flows


def _dirty_price(flows, y):
    total = 0.0
    for exponent, flow in flows:
        total += flow / safe_pow(1.0 + y, exponent, context="dated bond pricing")
    return total


def _analytics(structure, y):
    flows = _cash_flows(structure)
    dirty = 0.0
    weighted = 0.0
    convexity_sum = 0.0
    for exponent, flow in flows:
        discount = safe_pow(1.0 + y, exponent, context="dated bond analytics")
        pv = flow / discount
        dirty += pv
        weighted += exponent * pv
        convexity_sum += exponent * (exponent + 1.0) * flow / safe_pow(1.0 + y, exponent + 2.0, context="dated bond convexity")
    m = structure["m"]
    mac_periods = weighted / dirty
    mac_years = mac_periods / m
    modified_years = mac_years / (1.0 + y)
    convexity = convexity_sum / dirty / (m * m)
    return {
        "dirty": dirty,
        "mac_periods": mac_periods,
        "mac_years": mac_years,
        "modified_years": modified_years,
        "convexity": convexity,
    }


def _inputs(structure, y_value=None, y_periodic=None):
    payload = {
        "face_value": structure["face"],
        "coupon_rate": structure["coupon"],
        "settlement_date": structure["settlement"].isoformat(),
        "maturity_date": structure["maturity"].isoformat(),
        "coupons_per_year": structure["m"],
        "day_count": structure["day_count"],
    }
    if y_value is not None:
        payload["ytm"] = y_value
    return payload


def _dates_outputs(structure):
    return {
        "coupon_payment": structure["coupon_payment"],
        "fraction_of_period_elapsed": structure["fraction"],
        "last_coupon_date": structure["last_coupon"].isoformat(),
        "next_coupon_date": structure["next_coupon"].isoformat(),
        "remaining_coupon_periods": len(structure["payment_dates"]),
    }


_DATE_UNITS = {
    "coupon_payment": "currency per period",
    "fraction_of_period_elapsed": "decimal fraction of a coupon period",
    "last_coupon_date": "date (YYYY-MM-DD)",
    "next_coupon_date": "date (YYYY-MM-DD)",
    "remaining_coupon_periods": "count",
}


# ---------------------------------------------------------------------------
# Public calculations
# ---------------------------------------------------------------------------

def accrued_interest(
    face_value,
    coupon_rate,
    settlement_date,
    maturity_date,
    coupons_per_year=1,
    day_count="actual/actual",
):
    """Accrued interest between the previous coupon date and settlement."""
    structure = _validate_common(
        face_value, coupon_rate, settlement_date, maturity_date, coupons_per_year, day_count
    )
    result = {"accrued_interest": clean_float(structure["accrued"])}
    result.update(_dates_outputs(structure))
    result["days_accrued"] = structure["actual_days"]
    units = {"accrued_interest": "currency", "days_accrued": "days"}
    units.update(_DATE_UNITS)
    return make_result(
        "accrued_interest",
        _inputs(structure),
        result,
        units,
        _F_ACCRUED,
        _A_ACCRUED,
    )


def bond_price_on_date(
    face_value,
    coupon_rate,
    settlement_date,
    maturity_date,
    ytm,
    coupons_per_year=1,
    day_count="actual/actual",
):
    """Clean and dirty price of a fixed-coupon bond for a settlement date."""
    structure = _validate_common(
        face_value, coupon_rate, settlement_date, maturity_date, coupons_per_year, day_count
    )
    ytm_value, y = _periodic_yield(ytm, structure["m"])
    flows = _cash_flows(structure)
    dirty = _dirty_price(flows, y)
    clean = dirty - structure["accrued"]
    result = {
        "clean_price": clean_float(clean),
        "dirty_price": clean_float(dirty),
        "accrued_interest": clean_float(structure["accrued"]),
        "periodic_yield": y,
    }
    result.update(_dates_outputs(structure))
    units = {
        "clean_price": "currency",
        "dirty_price": "currency",
        "accrued_interest": "currency",
        "periodic_yield": "decimal per period",
    }
    units.update(_DATE_UNITS)
    return make_result(
        "bond_price_on_date",
        _inputs(structure, ytm_value),
        result,
        units,
        _F_PRICE_DATE,
        _A_PRICE_DATE,
    )


def bond_ytm_on_date(
    clean_price,
    face_value,
    coupon_rate,
    settlement_date,
    maturity_date,
    coupons_per_year=1,
    day_count="actual/actual",
):
    """Yield to maturity from a clean price for a settlement date."""
    clean_target = require_positive("clean_price", clean_price)
    structure = _validate_common(
        face_value, coupon_rate, settlement_date, maturity_date, coupons_per_year, day_count
    )
    dirty_target = clean_target + structure["accrued"]
    flows = _cash_flows(structure)

    def dirty_at(y):
        return _dirty_price(flows, y)

    hi = 1.0
    for _ in range(200):
        if dirty_at(hi) <= dirty_target:
            break
        hi *= 2.0
    else:
        raise ConvergenceError(
            "Could not bracket the yield to maturity: dirty price is below the amount attainable at very high yields."
        )
    delta = 0.5
    lo = -1.0 + delta
    while dirty_at(lo) < dirty_target:
        delta /= 2.0
        lo = -1.0 + delta
        if delta < 1e-15:
            raise ConvergenceError(
                "Could not bracket the yield to maturity: dirty price is too high to be attained near a -100% periodic yield."
            )
    for _ in range(300):
        mid = 0.5 * (lo + hi)
        if mid <= lo or mid >= hi:
            break
        if dirty_at(mid) > dirty_target:
            lo = mid
        else:
            hi = mid
    y = 0.5 * (lo + hi)
    m = structure["m"]
    result = {
        "ytm": clean_float(y * m),
        "ytm_annual_effective": clean_float(safe_pow(1.0 + y, m, context="dated bond effective yield") - 1.0),
        "periodic_yield": y,
        "dirty_price": clean_float(dirty_target),
        "clean_price": clean_target,
        "accrued_interest": clean_float(structure["accrued"]),
    }
    result.update(_dates_outputs(structure))
    units = {
        "ytm": "decimal (nominal annual, compounded coupons_per_year times per year)",
        "ytm_annual_effective": "decimal (effective annual)",
        "periodic_yield": "decimal per period",
        "dirty_price": "currency",
        "clean_price": "currency",
        "accrued_interest": "currency",
    }
    units.update(_DATE_UNITS)
    inputs = _inputs(structure)
    inputs["clean_price"] = clean_target
    return make_result(
        "bond_ytm_on_date",
        inputs,
        result,
        units,
        _F_YTM_DATE,
        _A_YTM_DATE,
    )


def macaulay_duration_on_date(
    face_value,
    coupon_rate,
    ytm,
    settlement_date,
    maturity_date,
    coupons_per_year=1,
    day_count="actual/actual",
):
    """Macaulay duration for a settlement date between coupon dates."""
    structure = _validate_common(
        face_value, coupon_rate, settlement_date, maturity_date, coupons_per_year, day_count
    )
    ytm_value, y = _periodic_yield(ytm, structure["m"])
    metrics = _analytics(structure, y)
    result = {
        "macaulay_duration_years": clean_float(metrics["mac_years"]),
        "macaulay_duration_periods": clean_float(metrics["mac_periods"]),
        "dirty_price": clean_float(metrics["dirty"]),
        "accrued_interest": clean_float(structure["accrued"]),
    }
    units = {
        "macaulay_duration_years": "years",
        "macaulay_duration_periods": "coupon periods",
        "dirty_price": "currency",
        "accrued_interest": "currency",
    }
    return make_result(
        "macaulay_duration_on_date",
        _inputs(structure, ytm_value),
        result,
        units,
        _F_MAC_DATE,
        _A_MAC_DATE,
    )


def modified_duration_on_date(
    face_value,
    coupon_rate,
    ytm,
    settlement_date,
    maturity_date,
    coupons_per_year=1,
    day_count="actual/actual",
):
    """Modified duration for a settlement date between coupon dates."""
    structure = _validate_common(
        face_value, coupon_rate, settlement_date, maturity_date, coupons_per_year, day_count
    )
    ytm_value, y = _periodic_yield(ytm, structure["m"])
    metrics = _analytics(structure, y)
    result = {
        "modified_duration_years": clean_float(metrics["modified_years"]),
        "macaulay_duration_years": clean_float(metrics["mac_years"]),
        "dirty_price": clean_float(metrics["dirty"]),
        "accrued_interest": clean_float(structure["accrued"]),
    }
    units = {
        "modified_duration_years": "years",
        "macaulay_duration_years": "years",
        "dirty_price": "currency",
        "accrued_interest": "currency",
    }
    return make_result(
        "modified_duration_on_date",
        _inputs(structure, ytm_value),
        result,
        units,
        _F_MOD_DATE,
        _A_MOD_DATE,
    )


def convexity_on_date(
    face_value,
    coupon_rate,
    ytm,
    settlement_date,
    maturity_date,
    coupons_per_year=1,
    day_count="actual/actual",
):
    """Annualised convexity for a settlement date between coupon dates."""
    structure = _validate_common(
        face_value, coupon_rate, settlement_date, maturity_date, coupons_per_year, day_count
    )
    ytm_value, y = _periodic_yield(ytm, structure["m"])
    metrics = _analytics(structure, y)
    result = {
        "convexity": clean_float(metrics["convexity"]),
        "modified_duration_years": clean_float(metrics["modified_years"]),
        "dirty_price": clean_float(metrics["dirty"]),
        "accrued_interest": clean_float(structure["accrued"]),
    }
    units = {
        "convexity": "years^2",
        "modified_duration_years": "years",
        "dirty_price": "currency",
        "accrued_interest": "currency",
    }
    return make_result(
        "convexity_on_date",
        _inputs(structure, ytm_value),
        result,
        units,
        _F_CONV_DATE,
        _A_CONV_DATE,
    )


# ---------------------------------------------------------------------------
# Registry specifications
# ---------------------------------------------------------------------------

def _date_parameters(extra):
    base = {
        "face_value": {"type": "number", "kind": "money", "required": True, "unit": "currency", "description": "Par (face) value of the bond."},
        "coupon_rate": {"type": "number", "kind": "rate", "required": True, "unit": "decimal (nominal annual)", "description": "Annual coupon rate; periodic coupon = face_value * coupon_rate / coupons_per_year."},
    }
    base.update(extra)
    base["coupons_per_year"] = {"type": "integer", "kind": "frequency", "required": False, "default": 1, "unit": "coupons per year", "description": "Coupon payments per year; must be one of 1, 2, 3, 4, 6, 12."}
    base["day_count"] = {"type": "string", "kind": "choice", "choices": list(DAY_COUNTS), "required": False, "default": "actual/actual", "unit": "label", "description": "Day-count convention for the elapsed-period fraction: 'actual/actual' (ICMA), '30/360' (US SIFMA), 'actual/365' or 'actual/360'."}
    return base


_RATE_CONVENTION_DATE = (
    "coupon_rate and ytm are nominal annual decimals compounded coupons_per_year times per year; "
    "periodic coupon = face_value * coupon_rate / m, periodic yield = ytm / m, effective annual yield = (1 + ytm/m)^m - 1. "
    "Elapsed coupon-period fraction f follows the day_count convention; fractional periods are discounted with compound exponents."
)

_DATE_OUTPUTS = {
    "coupon_payment": {"unit": "currency per period", "description": "Coupon paid each period."},
    "fraction_of_period_elapsed": {"unit": "decimal fraction of a coupon period", "description": "f under the chosen day_count convention."},
    "last_coupon_date": {"unit": "date (YYYY-MM-DD)", "description": "Most recent coupon date on or before settlement."},
    "next_coupon_date": {"unit": "date (YYYY-MM-DD)", "description": "Next coupon date strictly after settlement."},
    "remaining_coupon_periods": {"unit": "count", "description": "Number of coupon payments remaining after settlement."},
}


def _dated_spec(name, title, description, formula, assumptions, parameters, outputs, primary, *, include_date_outputs=False):
    outputs_full = dict(outputs)
    if include_date_outputs:
        outputs_full.update(_DATE_OUTPUTS)
    return {
        "name": name,
        "category": "bond_valuation",
        "title": title,
        "description": description,
        "formula": formula,
        "rate_convention": _RATE_CONVENTION_DATE,
        "parameters": parameters,
        "outputs": outputs_full,
        "assumptions": assumptions,
        "primary_output": primary,
    }


_DATES_PARAMS = {
    "settlement_date": {"type": "string", "kind": "date", "required": True, "unit": "date (YYYY-MM-DD)", "description": "Settlement (pricing) date strictly before maturity_date."},
    "maturity_date": {"type": "string", "kind": "date", "required": True, "unit": "date (YYYY-MM-DD)", "description": "Maturity date; the coupon schedule is generated backwards from it."},
}

_YTM_PARAM = {"type": "number", "kind": "rate", "required": True, "unit": "decimal (nominal annual)", "description": "Yield to maturity quoted as a nominal annual rate compounded coupons_per_year times per year."}

SPECS = {
    "accrued_interest": _dated_spec(
        "accrued_interest",
        "Accrued Interest",
        "Accrued interest between the previous coupon date and settlement under an explicit day-count convention.",
        _F_ACCRUED,
        _A_ACCRUED,
        _date_parameters({**_DATES_PARAMS}),
        {
            "accrued_interest": {"unit": "currency", "description": "Interest accrued since the last coupon date."},
            "days_accrued": {"unit": "days", "description": "Actual calendar days from last_coupon_date to settlement_date."},
        },
        "accrued_interest",
        include_date_outputs=True,
    ),
    "bond_price_on_date": _dated_spec(
        "bond_price_on_date",
        "Bond Price (Settlement Date)",
        "Clean and dirty price of a fixed-coupon bond settled between coupon dates, with accrued interest.",
        _F_PRICE_DATE,
        _A_PRICE_DATE,
        _date_parameters({**_DATES_PARAMS, "ytm": _YTM_PARAM}),
        {
            "clean_price": {"unit": "currency", "description": "Dirty price minus accrued interest."},
            "dirty_price": {"unit": "currency", "description": "Present value of all remaining cash flows including accrued interest."},
            "accrued_interest": {"unit": "currency", "description": "Coupon payment * fraction_of_period_elapsed."},
            "periodic_yield": {"unit": "decimal per period", "description": "ytm / coupons_per_year."},
        },
        "clean_price",
        include_date_outputs=True,
    ),
    "bond_ytm_on_date": _dated_spec(
        "bond_ytm_on_date",
        "Yield to Maturity (Settlement Date)",
        "Yield to maturity from a clean price for settlement between coupon dates.",
        _F_YTM_DATE,
        _A_YTM_DATE,
        _date_parameters({"clean_price": {"type": "number", "kind": "money", "required": True, "unit": "currency", "description": "Clean price on settlement_date (> 0)."}, **_DATES_PARAMS}),
        {
            "ytm": {"unit": "decimal (nominal annual, compounded coupons_per_year times per year)", "description": "Yield to maturity."},
            "ytm_annual_effective": {"unit": "decimal (effective annual)", "description": "(1 + periodic_yield)^coupons_per_year - 1."},
            "periodic_yield": {"unit": "decimal per period", "description": "ytm / coupons_per_year."},
            "dirty_price": {"unit": "currency", "description": "clean_price + accrued_interest."},
            "clean_price": {"unit": "currency", "description": "Supplied clean price."},
            "accrued_interest": {"unit": "currency", "description": "Accrued interest at settlement."},
        },
        "ytm",
        include_date_outputs=True,
    ),
    "macaulay_duration_on_date": _dated_spec(
        "macaulay_duration_on_date",
        "Macaulay Duration (Settlement Date)",
        "Macaulay duration with fractional coupon periods from settlement under the day-count convention.",
        _F_MAC_DATE,
        _A_MAC_DATE,
        _date_parameters({**_DATES_PARAMS, "ytm": _YTM_PARAM}),
        {
            "macaulay_duration_years": {"unit": "years", "description": "Macaulay duration in years."},
            "macaulay_duration_periods": {"unit": "coupon periods", "description": "Macaulay duration in coupon periods."},
            "dirty_price": {"unit": "currency", "description": "Dirty price at the given yield."},
            "accrued_interest": {"unit": "currency", "description": "Accrued interest at settlement."},
        },
        "macaulay_duration_years",
    ),
    "modified_duration_on_date": _dated_spec(
        "modified_duration_on_date",
        "Modified Duration (Settlement Date)",
        "Modified duration with fractional coupon periods from settlement under the day-count convention.",
        _F_MOD_DATE,
        _A_MOD_DATE,
        _date_parameters({**_DATES_PARAMS, "ytm": _YTM_PARAM}),
        {
            "modified_duration_years": {"unit": "years", "description": "Modified duration in years."},
            "macaulay_duration_years": {"unit": "years", "description": "Macaulay duration in years."},
            "dirty_price": {"unit": "currency", "description": "Dirty price at the given yield."},
            "accrued_interest": {"unit": "currency", "description": "Accrued interest at settlement."},
        },
        "modified_duration_years",
    ),
    "convexity_on_date": _dated_spec(
        "convexity_on_date",
        "Convexity (Settlement Date)",
        "Annualised convexity with fractional coupon periods from settlement under the day-count convention.",
        _F_CONV_DATE,
        _A_CONV_DATE,
        _date_parameters({**_DATES_PARAMS, "ytm": _YTM_PARAM}),
        {
            "convexity": {"unit": "years^2", "description": "Annualised convexity."},
            "modified_duration_years": {"unit": "years", "description": "Modified duration in years."},
            "dirty_price": {"unit": "currency", "description": "Dirty price at the given yield."},
            "accrued_interest": {"unit": "currency", "description": "Accrued interest at settlement."},
        },
        "convexity",
    ),
}
