"""Time value of money calculations.

Rate conventions used throughout this module
--------------------------------------------
* ``rate`` is a nominal annual decimal rate (8% -> 0.08).
* ``compounding_frequency`` (m) converts the nominal annual rate to a
  periodic rate: r_period = rate / m. With m = 1 the nominal annual rate
  equals the effective annual rate.
* ``years`` is time in years; the number of periods is n = years * m.
* ``npv`` and ``irr`` work on cash flows spaced one period apart. The
  ``rate`` passed to them is a nominal annual rate converted with
  ``periods_per_year`` to the periodic rate that matches the cash-flow
  spacing. Pass the periodic rate with periods_per_year=1 if the cash
  flows are not annual.
"""
from __future__ import annotations

import math

from .core import (
    AmbiguousSolutionError,
    CalculationError,
    InputValidationError,
    UndefinedCalculationError,
    as_bool,
    as_choice,
    as_int,
    as_number,
    as_vector,
    clean_float,
    make_result,
    require_nonnegative,
    require_positive,
    require_rate,
    safe_pow,
)

# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

_TIMINGS = ("end", "begin")

# Highest polynomial degree for which non-conventional cash flows are solved
# exactly with Rolle root isolation. Conventional cash flows use a direct
# bracket+bisection path with no degree limit. Keep this below Python's
# recursion limit (the isolation recurses once per derivative order).
_MAX_EXACT_IRR_DEGREE = 400
# Roots whose dimensionless sensitivity indicator is below this value are
# reported as ill-conditioned (near-multiple roots).
_ILL_CONDITIONED_THRESHOLD = 1e-6


def _annual_to_periodic(rate, compounding_frequency, *, rate_name="rate"):
    """Convert a nominal annual rate to (rate, periodic_rate, frequency)."""
    m = as_int("compounding_frequency", compounding_frequency, minimum=1)
    rate_value = as_number(rate_name, rate)
    periodic = rate_value / m
    if periodic <= -1.0:
        raise InputValidationError(
            f"Periodic rate ({rate_name}/{m}) must be greater than -1 (got {periodic}).",
            hint="A nominal annual rate divided by the compounding frequency cannot be -100% or lower.",
        )
    return rate_value, periodic, m


def _annuity_factor(periodic, periods, timing):
    """Return (annuity_pv_factor, annuity_fv_factor) for one unit payment."""
    if periodic == 0.0:
        pv_factor = float(periods)
        fv_factor = float(periods)
    else:
        growth = safe_pow(1.0 + periodic, periods, context="annuity compounding")
        pv_factor = (1.0 - 1.0 / growth) / periodic
        fv_factor = (growth - 1.0) / periodic
    if timing == "begin":
        pv_factor *= 1.0 + periodic
        fv_factor *= 1.0 + periodic
    return pv_factor, fv_factor


# ---------------------------------------------------------------------------
# Polynomial root isolation for IRR
# ---------------------------------------------------------------------------

def _poly_eval(coeffs, x):
    acc = 0.0
    for c in reversed(coeffs):
        acc = acc * x + c
    return acc


def _poly_magnitude(coeffs, x):
    acc = 0.0
    for c in reversed(coeffs):
        acc = acc * abs(x) + abs(c)
    return acc


def _bisect(coeffs, lo, hi, sign_lo):
    """Bisect a sign change on (lo, hi); ``lo`` may be 0 (never evaluated)."""
    for _ in range(300):
        mid = 0.5 * (lo + hi)
        if mid <= lo or mid >= hi:
            break
        value = _poly_eval(coeffs, mid)
        if value == 0.0:
            return mid
        if (value > 0.0) == (sign_lo > 0.0):
            lo = mid
        else:
            hi = mid
        if hi - lo <= 1e-16 * max(1.0, abs(mid)):
            break
    return 0.5 * (lo + hi)


def _trim_coefficients(coeffs):
    trimmed = [float(c) for c in coeffs]
    while len(trimmed) > 1 and trimmed[-1] == 0.0:
        trimmed.pop()
    return trimmed


def _normalize_coefficients(coeffs):
    scale = max(abs(c) for c in coeffs)
    if scale == 0.0:
        return []
    return [c / scale for c in coeffs]


def _poly_sign_at_r(coeffs, r):
    """Sign of NPV(r) = P(1/(1+r)) for normalised coefficients, without overflow.

    For r >= 0 the direct Horner evaluation is bounded because x = 1/(1+r) <= 1.
    For -1 < r < 0 the substitution y = 1+r in (0, 1) evaluates the reversed
    polynomial Q(y) = x^-d P(x), which has the same sign as P(x) and stays
    bounded for any degree.
    """
    d = 1.0 + r
    if d <= 0.0:
        raise ValueError("rate must be greater than -1")
    if d >= 1.0:
        value = _poly_eval(coeffs, 1.0 / d)
    else:
        value = 0.0
        for c in coeffs:
            value = value * d + c
    return (value > 0.0) - (value < 0.0)


def _bisect_r(coeffs, lo, hi, sign_lo):
    """Bisect a sign change in r-space to floating-point precision."""
    for _ in range(300):
        mid = 0.5 * (lo + hi)
        if mid <= lo or mid >= hi:
            break
        sign = _poly_sign_at_r(coeffs, mid)
        if sign == 0:
            return mid
        if sign == sign_lo:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def _conventional_irr(coeffs):
    """Unique real IRR of conventional cash flows, or None if it does not exist.

    One sign change means at most one positive root of P(x) (Descartes' rule of
    signs), so a single sign-change bracket in r determines it. Cost is
    O(degree) per evaluation and independent of the number of bisection steps.
    """
    coeffs = _normalize_coefficients(coeffs)
    if not coeffs:
        return None
    lowest = next(c for c in coeffs if c != 0.0)
    if lowest > 0.0:
        # P(x) -> +0 as x -> 0+; orient so the sign at r -> +inf is negative.
        coeffs = [-c for c in coeffs]
    # As r -> -1+ (x -> +inf) the sign is positive (leading coefficient > 0).
    hi = 1.0
    hi_sign = _poly_sign_at_r(coeffs, hi)
    for _ in range(1024):
        if hi_sign <= 0:
            break
        hi *= 2.0
        if not math.isfinite(hi):
            raise ConvergenceError(
                "Could not bracket the IRR: no sign change within the floating-point range for r > -1.",
                hint="Check the cash flows; an IRR this close to -100% may be beyond double precision.",
            )
        hi_sign = _poly_sign_at_r(coeffs, hi)
    else:
        raise ConvergenceError("Could not bracket the IRR for conventional cash flows.")
    if hi_sign == 0:
        return hi
    delta = 1.0
    lo = 0.0
    lo_sign = _poly_sign_at_r(coeffs, lo)
    for _ in range(1100):
        if lo_sign >= 0:
            break
        delta *= 0.5
        lo = -1.0 + delta
        if lo <= -1.0 or delta == 0.0:
            raise ConvergenceError(
                "Could not bracket the IRR: the root lies within double-precision distance of -100%.",
                hint="Use mirr with explicit finance and reinvestment rates if the IRR is this extreme.",
            )
        lo_sign = _poly_sign_at_r(coeffs, lo)
    else:
        raise ConvergenceError("Could not bracket the IRR near -100%.")
    if lo_sign == 0:
        return lo
    return _bisect_r(coeffs, lo, hi, lo_sign)


def _refine_irr_in_r(coeffs, root):
    """Refine an x-space root in r-space to avoid cancellation near r = 0."""
    if root <= -1.0:
        return root
    span = 1e-6 * max(1.0, abs(root))
    lo = root - span
    hi = root + span
    if lo <= -1.0 or hi <= lo:
        return root
    sign_lo = _poly_sign_at_r(coeffs, lo)
    sign_hi = _poly_sign_at_r(coeffs, hi)
    if sign_lo == 0:
        return lo
    if sign_hi == 0:
        return hi
    if sign_lo == sign_hi:
        # Even-multiplicity root (no sign change) or two roots inside the span.
        return root
    return _bisect_r(coeffs, lo, hi, sign_lo)


def _condition_indicator(coeffs, r):
    """Dimensionless sensitivity |dNPV/dr| * |1+r| / sum(|CF_t| x^t) at a root.

    Small values mean a near-multiple root: the NPV curve barely changes sign at
    the root and the root is ill-conditioned. Evaluated in scaled form so the
    computation cannot overflow for any degree.
    """
    d = 1.0 + r
    if d <= 0.0 or not coeffs:
        return 0.0
    degree = len(coeffs) - 1
    if d >= 1.0:
        x = 1.0 / d
        derivative = [i * coeffs[i] for i in range(1, len(coeffs))]
        p_prime = _poly_eval(derivative, x) if derivative else 0.0
        magnitude = 0.0
        for c in reversed(coeffs):
            magnitude = magnitude * x + abs(c)
        return abs(p_prime) * x / magnitude if magnitude > 0.0 else 0.0
    y = d
    rev = list(reversed(coeffs))
    q = _poly_eval(rev, y)
    dq = _poly_eval([i * rev[i] for i in range(1, len(rev))], y) if len(rev) > 1 else 0.0
    t_value = degree * q - y * dq
    q_abs = _poly_eval([abs(c) for c in rev], y)
    return abs(t_value) / q_abs if q_abs > 0.0 else 0.0


def _root_conditions(cash_flows, roots):
    coeffs = _normalize_coefficients(_trim_coefficients(cash_flows))
    if not coeffs:
        return [0.0 for _ in roots]
    return [clean_float(_condition_indicator(coeffs, root)) for root in roots]


def _positive_poly_roots(coeffs):
    """Return all positive real roots of a polynomial (ascending coefficients).

    Uses Rolle's theorem: the positive roots of the derivative partition
    (0, +inf) into intervals on which the polynomial is monotone, so each
    interval contains at most one root, which is found by bisection. Roots
    of even multiplicity (touching zero without crossing) are recovered
    from critical points where the polynomial itself is zero.
    """
    coeffs = list(coeffs)
    while len(coeffs) > 1 and coeffs[-1] == 0.0:
        coeffs.pop()
    if len(coeffs) <= 1:
        return []
    if len(coeffs) == 2:
        c0, c1 = coeffs
        if c1 == 0.0:
            return []
        x = -c0 / c1
        return [x] if x > 0.0 else []

    derivative = [i * coeffs[i] for i in range(1, len(coeffs))]
    critical = sorted(set(_positive_poly_roots(derivative)))
    roots = []

    def is_zero_at(x):
        return abs(_poly_eval(coeffs, x)) <= 1e-12 * _poly_magnitude(coeffs, x)

    for x in critical:
        if is_zero_at(x):
            roots.append(x)

    lowest_nonzero = next(c for c in coeffs if c != 0.0)
    lead = coeffs[-1]

    bounds = [0.0] + critical + [math.inf]
    for a, b in zip(bounds, bounds[1:]):
        if a == 0.0:
            sign_a = 1.0 if lowest_nonzero > 0 else -1.0
        else:
            if is_zero_at(a):
                # Root at the left endpoint already recorded; monotone on (a, b).
                continue
            sign_a = 1.0 if _poly_eval(coeffs, a) > 0 else -1.0

        if math.isinf(b):
            sign_b = 1.0 if lead > 0 else -1.0
            hi = max(1.0, a * 2.0)
            found_zero = False
            for _ in range(2000):
                if not math.isfinite(hi):
                    break
                value = _poly_eval(coeffs, hi)
                if value == 0.0:
                    roots.append(hi)
                    found_zero = True
                    break
                if (value > 0.0) == (lead > 0.0):
                    break
                hi *= 2.0
            if found_zero or not math.isfinite(hi):
                continue
            if (sign_b > 0) != (sign_a > 0):
                roots.append(_bisect(coeffs, a, hi, sign_a))
        else:
            if is_zero_at(b):
                continue
            sign_b = 1.0 if _poly_eval(coeffs, b) > 0 else -1.0
            if sign_a * sign_b < 0:
                roots.append(_bisect(coeffs, a, b, sign_a))

    roots.sort()
    unique = []
    for r in roots:
        if not unique or abs(r - unique[-1]) > 1e-9 * max(1.0, abs(r)):
            unique.append(r)
    return unique


def _count_sign_changes(cash_flows):
    nonzero = [cf for cf in cash_flows if cf != 0.0]
    changes = 0
    for previous, current in zip(nonzero, nonzero[1:]):
        if (previous > 0.0) != (current > 0.0):
            changes += 1
    return changes


def _irr_roots(cash_flows):
    """Return all periodic IRRs (r > -1) as a sorted list."""
    coeffs = _normalize_coefficients(_trim_coefficients(cash_flows))
    if not coeffs:
        return []
    sign_changes = _count_sign_changes(coeffs)
    if sign_changes == 0:
        return []
    if sign_changes == 1:
        # Conventional cash flows: unique root (if any), direct bracket in r.
        root = _conventional_irr(coeffs)
        return [] if root is None else [root]
    degree = len(coeffs) - 1
    if degree > _MAX_EXACT_IRR_DEGREE:
        raise CalculationError(
            f"Exact IRR root isolation is limited to degree {_MAX_EXACT_IRR_DEGREE} for non-conventional cash flows "
            f"(got {degree} periods with {sign_changes} sign changes).",
            hint="Use mirr (unique solution given finance and reinvestment rates) or aggregate cash flows into fewer periods.",
        )
    # Non-conventional: isolate all positive roots in x = 1/(1+r), then refine
    # each root in r-space.
    x_roots = _positive_poly_roots(coeffs)
    rates = []
    for x in x_roots:
        if x <= 0.0:
            continue
        try:
            rate = 1.0 / x - 1.0
        except OverflowError:
            continue
        if math.isfinite(rate) and rate > -1.0:
            rates.append(_refine_irr_in_r(coeffs, rate))
    rates.sort()
    unique = []
    for r in rates:
        if not unique or abs(r - unique[-1]) > 1e-9 * max(1.0, abs(r)):
            unique.append(r)
    return unique


# ---------------------------------------------------------------------------
# Formulas and assumptions (shared by functions and registry specs)
# ---------------------------------------------------------------------------

_F_PV = "PV = FV / (1 + r/m)^(n*m)"
_A_PV = [
    "rate is a nominal annual decimal rate; r/m is the periodic rate and must exceed -1.",
    "compounding_frequency m is the number of compounding periods per year (m = 1 means annual compounding).",
    "years is time in years; n*m is the total number of compounding periods.",
    "No taxes, fees or inflation adjustments are applied.",
]

_F_FV = "FV = PV * (1 + r/m)^(n*m)"
_A_FV = [
    "rate is a nominal annual decimal rate; r/m is the periodic rate and must exceed -1.",
    "compounding_frequency m is the number of compounding periods per year (m = 1 means annual compounding).",
    "years is time in years; n*m is the total number of compounding periods.",
    "No taxes, fees or inflation adjustments are applied.",
]

_F_NPV = "NPV = sum_{t=0}^{T-1} CF_t / (1 + r/m)^t, where r is the nominal annual rate and m = periods_per_year"
_A_NPV = [
    "Cash flows are equally spaced, one per period, with CF_0 occurring at t = 0 (today).",
    "rate is a nominal annual decimal rate; the periodic discount rate r/m must exceed -1 and must match the cash-flow period length.",
    "periods_per_year defaults to 1: with annual cash flows and an annual rate, r/m is the annual rate.",
    "Cash flows are assumed to occur at the end of each period (except CF_0).",
]

_F_IRR = "Solve NPV(r) = sum_{t=0}^{T-1} CF_t / (1 + r)^t = 0 for the periodic IRR r; annualise explicitly."
_A_IRR = [
    "Cash flows are equally spaced, one per period, with CF_0 at t = 0.",
    "Conventional cash flows (one sign change) have at most one real IRR, solved by a monotone bracket and bisection in r-space (linear in the number of periods).",
    "Non-conventional cash flows are isolated in x = 1/(1+r) with Rolle's theorem on the derivative and refined in r-space; a single root is reported only when it is the unique real root.",
    "irr_annual_effective = (1 + irr_periodic)^periods_per_year - 1 (effective annualisation).",
    "irr_annual_nominal = irr_periodic * periods_per_year (nominal annualisation, no compounding).",
    "Non-conventional cash flows (more than one sign change) can produce multiple or no IRRs; use mirr for a unique reinvestment-based rate.",
    "Roots are labelled ill_conditioned when the dimensionless sensitivity |dNPV/dr| * |1+r| / sum(|CF_t| x^t) is below 1e-6, which happens at near-multiple roots.",
]

_F_IRR_CANDIDATES = "Solve NPV(r) = sum CF_t / (1 + r)^t = 0 for all real roots r > -1."
_A_IRR_CANDIDATES = [
    "All positive roots of P(x) = sum CF_t x^t are isolated with Rolle's theorem in x = 1/(1+r) and refined in r-space.",
    "Each root carries a condition_number; values below 1e-6 mark near-multiple (ill-conditioned) roots that are sensitive to small cash-flow changes.",
    "Non-conventional cash flows above 400 periods are rejected explicitly to bound the cost of polynomial root isolation; use mirr instead.",
    "Multiple roots mean IRR is not a unique decision criterion for these cash flows.",
]

_F_MIRR = "MIRR = (FV_positive / -PV_negative)^(1/n) - 1, where FV_positive = sum CF_t^+ * (1 + rr)^(n-t) and PV_negative = sum CF_t^- / (1 + rf)^t"
_A_MIRR = [
    "Positive cash flows are reinvested at reinvestment_rate; negative cash flows are financed at finance_rate.",
    "finance_rate and reinvestment_rate are nominal annual decimals converted to periodic rates by periods_per_year.",
    "n = number of periods = len(cash_flows) - 1; cash flows occur one per period with CF_0 at t = 0.",
    "MIRR is unique whenever there is at least one positive and one negative cash flow, so it resolves the multiple-IRR ambiguity of non-conventional cash flows.",
    "mirr_annual_effective = (1 + mirr_periodic)^periods_per_year - 1; mirr_annual_nominal = mirr_periodic * periods_per_year.",
]

_F_ANNUITY_PV = "PV = PMT * [1 - (1 + r/m)^(-n*m)] / (r/m) * (1 + r/m if timing='begin')"
_A_ANNUITY_PV = [
    "timing='end' is an ordinary annuity (payments at period end); timing='begin' is an annuity due (payments at period start).",
    "rate is a nominal annual decimal rate; r/m is the periodic rate and must exceed -1.",
    "All payments are equal and occur once per period; n*m payments in total.",
    "When the periodic rate is zero the formula reduces to PV = PMT * n*m.",
]

_F_ANNUITY_FV = "FV = PMT * [(1 + r/m)^(n*m) - 1] / (r/m) * (1 + r/m if timing='begin')"
_A_ANNUITY_FV = [
    "timing='end' is an ordinary annuity; timing='begin' is an annuity due.",
    "rate is a nominal annual decimal rate; r/m is the periodic rate and must exceed -1.",
    "All payments are equal and occur once per period; n*m payments in total.",
    "When the periodic rate is zero the formula reduces to FV = PMT * n*m.",
]

_F_ANNUITY_PAYMENT = (
    "PMT = PV / {[1 - (1 + r/m)^(-n*m)] / (r/m)} or PMT = FV / {[(1 + r/m)^(n*m) - 1] / (r/m)}, "
    "with (1 + r/m) applied for timing='begin'"
)
_A_ANNUITY_PAYMENT = [
    "Provide exactly one of present_value (loan payment) or future_value (sinking-fund deposit).",
    "timing='end' is an ordinary annuity; timing='begin' is an annuity due.",
    "rate is a nominal annual decimal rate; r/m is the periodic rate and must exceed -1.",
    "years must be strictly positive; when the periodic rate is zero PMT = PV/n or FV/n.",
]

_F_PERPETUITY = "PV = PMT / r"
_A_PERPETUITY = [
    "The first payment occurs at the end of period 1 and payments continue forever.",
    "rate is a decimal discount rate per payment period (nominal annual divided by payments_per_year).",
    "rate must be strictly positive for a finite present value.",
]

_F_GROWING_PERPETUITY = "PV = PMT / (r - g)"
_A_GROWING_PERPETUITY = [
    "PMT is the next payment (at the end of period 1); payments grow by g each period forever.",
    "rate and growth_rate are decimals per payment period; rate must exceed growth_rate and both must exceed -1.",
    "The formula diverges when growth_rate >= rate.",
]

_F_EAR = "EAR = (1 + r/m)^m - 1, or EAR = e^r - 1 when continuous=True"
_A_EAR = [
    "nominal_rate is the nominal annual decimal rate; m = compounding_frequency.",
    "With continuous=True the nominal rate is continuously compounded and EAR = e^r - 1.",
    "The periodic rate is r/m; the periodic rate must exceed -1 for discrete compounding.",
    "EAR is an effective annual rate and is independent of the nominal quoting frequency.",
]


# ---------------------------------------------------------------------------
# Public calculations
# ---------------------------------------------------------------------------

def pv(future_value, rate, years, compounding_frequency=1):
    """Present value of a single future amount."""
    future = as_number("future_value", future_value)
    rate_value, periodic, m = _annual_to_periodic(rate, compounding_frequency)
    years_value = require_nonnegative("years", years)
    periods = years_value * m
    discount = safe_pow(1.0 + periodic, periods, context="present value discounting")
    value = future / discount
    return make_result(
        "pv",
        {"future_value": future, "rate": rate_value, "years": years_value, "compounding_frequency": m},
        {"present_value": clean_float(value)},
        {"present_value": "currency"},
        _F_PV,
        _A_PV,
    )


def fv(present_value, rate, years, compounding_frequency=1):
    """Future value of a single present amount."""
    present = as_number("present_value", present_value)
    rate_value, periodic, m = _annual_to_periodic(rate, compounding_frequency)
    years_value = require_nonnegative("years", years)
    periods = years_value * m
    growth = safe_pow(1.0 + periodic, periods, context="future value compounding")
    value = present * growth
    return make_result(
        "fv",
        {"present_value": present, "rate": rate_value, "years": years_value, "compounding_frequency": m},
        {"future_value": clean_float(value)},
        {"future_value": "currency"},
        _F_FV,
        _A_FV,
    )


def npv(cash_flows, rate, periods_per_year=1):
    """Net present value of a series of equally spaced cash flows."""
    flows = as_vector("cash_flows", cash_flows)
    m = as_int("periods_per_year", periods_per_year, minimum=1)
    rate_value = as_number("rate", rate)
    periodic = rate_value / m
    if periodic <= -1.0:
        raise InputValidationError(
            f"Periodic discount rate (rate/{m}) must be greater than -1 (got {periodic})."
        )
    total = 0.0
    for t, flow in enumerate(flows):
        total += flow / safe_pow(1.0 + periodic, t, context="NPV discounting")
    return make_result(
        "npv",
        {"cash_flows": flows, "rate": rate_value, "periods_per_year": m},
        {
            "npv": clean_float(total),
            "periodic_discount_rate": periodic,
            "number_of_periods": len(flows),
        },
        {
            "npv": "currency",
            "periodic_discount_rate": "decimal per period",
            "number_of_periods": "count",
        },
        _F_NPV,
        _A_NPV,
    )


def irr(cash_flows, periods_per_year=1, allow_multiple=False):
    """Internal rate of return with explicit detection of multiple roots."""
    flows = as_vector("cash_flows", cash_flows, min_length=2)
    m = as_int("periods_per_year", periods_per_year, minimum=1)
    allow = as_bool("allow_multiple", allow_multiple)
    if not any(cf > 0.0 for cf in flows) or not any(cf < 0.0 for cf in flows):
        raise UndefinedCalculationError(
            "IRR is undefined: cash flows must include at least one positive and one negative amount.",
            details={"sign_changes": _count_sign_changes(flows)},
        )
    sign_changes = _count_sign_changes(flows)
    roots = _irr_roots(flows)
    if not roots:
        raise UndefinedCalculationError(
            "No real IRR exists for these cash flows (NPV never equals zero for any rate > -100%).",
            hint=(
                "Consider mirr with explicit finance and reinvestment rates, which has a unique solution "
                "whenever both positive and negative cash flows exist."
            ),
            details={"sign_changes": sign_changes},
        )
    conditions = _root_conditions(flows, roots)
    ill_conditioned = any(value < _ILL_CONDITIONED_THRESHOLD for value in conditions)
    periodic_roots = [clean_float(r) for r in roots]
    effective_roots = [clean_float(safe_pow(1.0 + r, m, context="IRR annualisation") - 1.0) for r in roots]
    nominal_roots = [clean_float(r * m) for r in roots]
    inputs = {"cash_flows": flows, "periods_per_year": m, "allow_multiple": allow}
    assumptions = list(_A_IRR)
    if sign_changes > 1:
        assumptions.append(
            f"Cash flows are non-conventional ({sign_changes} sign changes); multiple or no IRRs are possible."
        )
    if ill_conditioned:
        assumptions.append(
            f"At least one IRR root is ill-conditioned (sensitivity indicator below {_ILL_CONDITIONED_THRESHOLD:g}); "
            "near-multiple roots are highly sensitive to small changes in cash flows. Consider mirr for a stable ranking."
        )

    if len(roots) > 1 and not allow:
        raise AmbiguousSolutionError(
            f"Multiple IRRs exist ({len(roots)} real roots); IRR is not unique for these cash flows.",
            hint=(
                "Inspect all roots with irr_candidates(), call irr(..., allow_multiple=True) "
                "to receive every root explicitly flagged as ambiguous, or use mirr "
                "(unique given finance and reinvestment rates)."
            ),
            details={
                "sign_changes": sign_changes,
                "roots_periodic": periodic_roots,
                "roots_annual_effective": effective_roots,
                "roots_annual_nominal": nominal_roots,
                "condition_numbers": conditions,
            },
        )

    if len(roots) == 1:
        result = {
            "irr_periodic": periodic_roots[0],
            "irr_annual_effective": effective_roots[0],
            "irr_annual_nominal": nominal_roots[0],
            "number_of_roots": 1,
            "ambiguous": False,
            "ill_conditioned": ill_conditioned,
            "condition_number": conditions[0],
        }
        units = {
            "irr_periodic": "decimal per period",
            "irr_annual_effective": "decimal (effective annual)",
            "irr_annual_nominal": "decimal (nominal annual)",
            "number_of_roots": "count",
            "ambiguous": "boolean",
            "ill_conditioned": "boolean",
            "condition_number": "unitless sensitivity indicator",
        }
    else:
        result = {
            "irr_periodic": periodic_roots,
            "irr_annual_effective": effective_roots,
            "irr_annual_nominal": nominal_roots,
            "number_of_roots": len(roots),
            "ambiguous": True,
            "ill_conditioned": ill_conditioned,
            "condition_numbers": conditions,
        }
        units = {
            "irr_periodic": "decimal per period (list)",
            "irr_annual_effective": "decimal, effective annual (list)",
            "irr_annual_nominal": "decimal, nominal annual (list)",
            "number_of_roots": "count",
            "ambiguous": "boolean",
            "ill_conditioned": "boolean",
            "condition_numbers": "unitless sensitivity indicator (list)",
        }
        assumptions.append(
            "Multiple real roots were found; no root is designated as the unique IRR. Each root is listed."
        )
    return make_result("irr", inputs, result, units, _F_IRR, assumptions)


def irr_candidates(cash_flows, periods_per_year=1):
    """Return every real IRR (r > -1) without selecting a single one."""
    flows = as_vector("cash_flows", cash_flows, min_length=2)
    m = as_int("periods_per_year", periods_per_year, minimum=1)
    sign_changes = _count_sign_changes(flows)
    if not any(cf > 0.0 for cf in flows) or not any(cf < 0.0 for cf in flows):
        roots: list[float] = []
    else:
        roots = _irr_roots(flows)
    conditions = _root_conditions(flows, roots) if roots else []
    ill_conditioned = any(value < _ILL_CONDITIONED_THRESHOLD for value in conditions)
    periodic_roots = [clean_float(r) for r in roots]
    effective_roots = [clean_float(safe_pow(1.0 + r, m, context="IRR annualisation") - 1.0) for r in roots]
    nominal_roots = [clean_float(r * m) for r in roots]
    assumptions = list(_A_IRR_CANDIDATES)
    if sign_changes > 1:
        assumptions.append(f"Cash flows are non-conventional ({sign_changes} sign changes).")
    if not roots:
        assumptions.append("No real IRR exists for these cash flows; mirr may still be defined.")
    if ill_conditioned:
        assumptions.append(
            f"At least one root has sensitivity indicator below {_ILL_CONDITIONED_THRESHOLD:g} "
            "(near-multiple root); such roots are ill-conditioned."
        )
    return make_result(
        "irr_candidates",
        {"cash_flows": flows, "periods_per_year": m},
        {
            "roots_periodic": periodic_roots,
            "roots_annual_effective": effective_roots,
            "roots_annual_nominal": nominal_roots,
            "number_of_roots": len(roots),
            "sign_changes": sign_changes,
            "ambiguous": len(roots) > 1,
            "ill_conditioned": ill_conditioned,
            "condition_numbers": conditions,
        },
        {
            "roots_periodic": "decimal per period (list)",
            "roots_annual_effective": "decimal, effective annual (list)",
            "roots_annual_nominal": "decimal, nominal annual (list)",
            "number_of_roots": "count",
            "sign_changes": "count",
            "ambiguous": "boolean",
            "ill_conditioned": "boolean",
            "condition_numbers": "unitless sensitivity indicator (list)",
        },
        _F_IRR_CANDIDATES,
        assumptions,
    )


def mirr(cash_flows, finance_rate, reinvestment_rate, periods_per_year=1):
    """Modified internal rate of return with explicit finance and reinvestment rates."""
    flows = as_vector("cash_flows", cash_flows, min_length=2)
    m = as_int("periods_per_year", periods_per_year, minimum=1)
    finance_value = as_number("finance_rate", finance_rate)
    reinvest_value = as_number("reinvestment_rate", reinvestment_rate)
    finance_periodic = finance_value / m
    reinvest_periodic = reinvest_value / m
    if finance_periodic <= -1.0:
        raise InputValidationError(
            f"Periodic finance rate (finance_rate/{m}) must be greater than -1 (got {finance_periodic})."
        )
    if reinvest_periodic <= -1.0:
        raise InputValidationError(
            f"Periodic reinvestment rate (reinvestment_rate/{m}) must be greater than -1 (got {reinvest_periodic})."
        )
    if not any(cf < 0.0 for cf in flows):
        raise UndefinedCalculationError(
            "MIRR requires at least one negative cash flow (outflow).",
            details={"sign_changes": _count_sign_changes(flows)},
        )
    if not any(cf > 0.0 for cf in flows):
        raise UndefinedCalculationError(
            "MIRR requires at least one positive cash flow (inflow).",
            details={"sign_changes": _count_sign_changes(flows)},
        )
    n = len(flows) - 1
    pv_negative = 0.0
    fv_positive = 0.0
    for t, flow in enumerate(flows):
        if flow < 0.0:
            pv_negative += flow / safe_pow(1.0 + finance_periodic, t, context="MIRR financing")
        elif flow > 0.0:
            fv_positive += flow * safe_pow(1.0 + reinvest_periodic, n - t, context="MIRR reinvestment")
    ratio = fv_positive / (-pv_negative)
    mirr_periodic = safe_pow(ratio, 1.0 / n, context="MIRR root") - 1.0
    return make_result(
        "mirr",
        {
            "cash_flows": flows,
            "finance_rate": finance_value,
            "reinvestment_rate": reinvest_value,
            "periods_per_year": m,
        },
        {
            "mirr_periodic": clean_float(mirr_periodic),
            "mirr_annual_effective": clean_float(safe_pow(1.0 + mirr_periodic, m, context="MIRR annualisation") - 1.0),
            "mirr_annual_nominal": clean_float(mirr_periodic * m),
            "pv_negative_cash_flows": clean_float(pv_negative),
            "fv_positive_cash_flows": clean_float(fv_positive),
            "number_of_periods": n,
        },
        {
            "mirr_periodic": "decimal per period",
            "mirr_annual_effective": "decimal (effective annual)",
            "mirr_annual_nominal": "decimal (nominal annual)",
            "pv_negative_cash_flows": "currency",
            "fv_positive_cash_flows": "currency",
            "number_of_periods": "count",
        },
        _F_MIRR,
        _A_MIRR,
    )


def annuity_pv(payment, rate, years, compounding_frequency=1, timing="end"):
    """Present value of an ordinary annuity or annuity due."""
    amount = as_number("payment", payment)
    rate_value, periodic, m = _annual_to_periodic(rate, compounding_frequency)
    years_value = require_positive("years", years)
    timing_value = as_choice("timing", timing, _TIMINGS)
    periods = years_value * m
    pv_factor, _ = _annuity_factor(periodic, periods, timing_value)
    value = amount * pv_factor
    return make_result(
        "annuity_pv",
        {
            "payment": amount,
            "rate": rate_value,
            "years": years_value,
            "compounding_frequency": m,
            "timing": timing_value,
        },
        {"present_value": clean_float(value), "periodic_rate": periodic, "number_of_payments": periods},
        {"present_value": "currency", "periodic_rate": "decimal per period", "number_of_payments": "count"},
        _F_ANNUITY_PV,
        _A_ANNUITY_PV,
    )


def annuity_fv(payment, rate, years, compounding_frequency=1, timing="end"):
    """Future value of an ordinary annuity or annuity due."""
    amount = as_number("payment", payment)
    rate_value, periodic, m = _annual_to_periodic(rate, compounding_frequency)
    years_value = require_positive("years", years)
    timing_value = as_choice("timing", timing, _TIMINGS)
    periods = years_value * m
    _, fv_factor = _annuity_factor(periodic, periods, timing_value)
    value = amount * fv_factor
    return make_result(
        "annuity_fv",
        {
            "payment": amount,
            "rate": rate_value,
            "years": years_value,
            "compounding_frequency": m,
            "timing": timing_value,
        },
        {"future_value": clean_float(value), "periodic_rate": periodic, "number_of_payments": periods},
        {"future_value": "currency", "periodic_rate": "decimal per period", "number_of_payments": "count"},
        _F_ANNUITY_FV,
        _A_ANNUITY_FV,
    )


def annuity_payment(
    rate,
    years,
    compounding_frequency=1,
    present_value=None,
    future_value=None,
    timing="end",
):
    """Payment that amortises a present value or accumulates a future value."""
    rate_value, periodic, m = _annual_to_periodic(rate, compounding_frequency)
    years_value = require_positive("years", years)
    timing_value = as_choice("timing", timing, _TIMINGS)
    if (present_value is None) == (future_value is None):
        raise InputValidationError(
            "Provide exactly one of present_value or future_value (not both, not neither)."
        )
    periods = years_value * m
    pv_factor, fv_factor = _annuity_factor(periodic, periods, timing_value)
    if present_value is not None:
        base = as_number("present_value", present_value)
        payment = base / pv_factor
        kind = "loan"
    else:
        base = as_number("future_value", future_value)
        payment = base / fv_factor
        kind = "sinking_fund"
    return make_result(
        "annuity_payment",
        {
            "rate": rate_value,
            "years": years_value,
            "compounding_frequency": m,
            "present_value": present_value if present_value is not None else None,
            "future_value": future_value if future_value is not None else None,
            "timing": timing_value,
        },
        {
            "payment": clean_float(payment),
            "periodic_rate": periodic,
            "number_of_payments": periods,
            "annuity_kind": kind,
        },
        {
            "payment": "currency per period",
            "periodic_rate": "decimal per period",
            "number_of_payments": "count",
            "annuity_kind": "label",
        },
        _F_ANNUITY_PAYMENT,
        _A_ANNUITY_PAYMENT,
    )


def perpetuity_pv(payment, rate):
    """Present value of a level perpetuity (first payment one period ahead)."""
    amount = as_number("payment", payment)
    rate_value = as_number("rate", rate)
    if rate_value <= 0.0:
        raise UndefinedCalculationError(
            f"Perpetuity present value requires a strictly positive rate, got {rate_value}.",
            hint="A level perpetuity with rate <= 0 has no finite present value.",
        )
    value = amount / rate_value
    return make_result(
        "perpetuity_pv",
        {"payment": amount, "rate": rate_value},
        {"present_value": clean_float(value)},
        {"present_value": "currency"},
        _F_PERPETUITY,
        _A_PERPETUITY,
    )


def growing_perpetuity_pv(payment, rate, growth_rate):
    """Present value of a growing perpetuity (Gordon growth)."""
    amount = as_number("payment", payment)
    rate_value = require_rate("rate", rate)
    growth_value = require_rate("growth_rate", growth_rate)
    if rate_value <= growth_value:
        raise UndefinedCalculationError(
            f"Growing perpetuity requires rate > growth_rate, got rate={rate_value} and growth_rate={growth_value}.",
            hint="When growth is at least the discount rate the present value is infinite or undefined.",
        )
    value = amount / (rate_value - growth_value)
    return make_result(
        "growing_perpetuity_pv",
        {"payment": amount, "rate": rate_value, "growth_rate": growth_value},
        {"present_value": clean_float(value)},
        {"present_value": "currency"},
        _F_GROWING_PERPETUITY,
        _A_GROWING_PERPETUITY,
    )


def ear(nominal_rate, compounding_frequency=1, continuous=False):
    """Effective annual rate from a nominal annual rate."""
    rate_value = as_number("nominal_rate", nominal_rate)
    is_continuous = as_bool("continuous", continuous)
    if is_continuous:
        value = math.expm1(rate_value)
        result = {"effective_annual_rate": clean_float(value)}
        units = {"effective_annual_rate": "decimal (effective annual)"}
        inputs = {"nominal_rate": rate_value, "compounding_frequency": None, "continuous": True}
    else:
        m = as_int("compounding_frequency", compounding_frequency, minimum=1)
        periodic = rate_value / m
        if periodic <= -1.0:
            raise InputValidationError(
                f"Periodic rate (nominal_rate/{m}) must be greater than -1 (got {periodic})."
            )
        value = safe_pow(1.0 + periodic, m, context="effective annual rate") - 1.0
        result = {
            "effective_annual_rate": clean_float(value),
            "periodic_rate": periodic,
        }
        units = {
            "effective_annual_rate": "decimal (effective annual)",
            "periodic_rate": "decimal per period",
        }
        inputs = {"nominal_rate": rate_value, "compounding_frequency": m, "continuous": False}
    return make_result("ear", inputs, result, units, _F_EAR, _A_EAR)


# ---------------------------------------------------------------------------
# Registry specifications
# ---------------------------------------------------------------------------

def _spec(name, title, description, formula, assumptions, parameters, outputs, primary_output, rate_convention):
    return {
        "name": name,
        "category": "time_value_of_money",
        "title": title,
        "description": description,
        "formula": formula,
        "rate_convention": rate_convention,
        "parameters": parameters,
        "outputs": outputs,
        "assumptions": assumptions,
        "primary_output": primary_output,
    }


_RC_NOMINAL_FREQUENCY = (
    "rate is a nominal annual decimal rate; the periodic rate is rate / compounding_frequency "
    "and must exceed -1. With compounding_frequency = 1 the nominal annual rate equals the effective annual rate."
)
_RC_NOMINAL_CASHFLOW = (
    "rate is a nominal annual decimal rate converted to the periodic discount rate rate / periods_per_year; "
    "the periodic rate must match the cash-flow spacing and exceed -1."
)

SPECS = {
    "pv": _spec(
        "pv",
        "Present Value",
        "Discount a single future amount back to today.",
        _F_PV,
        _A_PV,
        {
            "future_value": {"type": "number", "kind": "money", "required": True, "unit": "currency", "description": "Amount received in the future."},
            "rate": {"type": "number", "kind": "rate", "required": True, "unit": "decimal (nominal annual)", "description": "Nominal annual discount rate."},
            "years": {"type": "number", "kind": "time", "required": True, "unit": "years", "description": "Time until the future amount is received."},
            "compounding_frequency": {"type": "integer", "kind": "frequency", "required": False, "default": 1, "unit": "periods per year", "description": "Compounding periods per year (1 = annual)."},
        },
        {"present_value": {"unit": "currency", "description": "Present value of the future amount."}},
        "present_value",
        _RC_NOMINAL_FREQUENCY,
    ),
    "fv": _spec(
        "fv",
        "Future Value",
        "Compound a single present amount forward to a future date.",
        _F_FV,
        _A_FV,
        {
            "present_value": {"type": "number", "kind": "money", "required": True, "unit": "currency", "description": "Amount invested today."},
            "rate": {"type": "number", "kind": "rate", "required": True, "unit": "decimal (nominal annual)", "description": "Nominal annual interest rate."},
            "years": {"type": "number", "kind": "time", "required": True, "unit": "years", "description": "Investment horizon in years."},
            "compounding_frequency": {"type": "integer", "kind": "frequency", "required": False, "default": 1, "unit": "periods per year", "description": "Compounding periods per year (1 = annual)."},
        },
        {"future_value": {"unit": "currency", "description": "Future value of the present amount."}},
        "future_value",
        _RC_NOMINAL_FREQUENCY,
    ),
    "npv": _spec(
        "npv",
        "Net Present Value",
        "Discount an equally spaced cash-flow stream at a periodic discount rate.",
        _F_NPV,
        _A_NPV,
        {
            "cash_flows": {"type": "list[number]", "kind": "cash_flow", "required": True, "unit": "currency", "description": "Cash flows per period, first element at t = 0."},
            "rate": {"type": "number", "kind": "rate", "required": True, "unit": "decimal (nominal annual)", "description": "Nominal annual discount rate."},
            "periods_per_year": {"type": "integer", "kind": "frequency", "required": False, "default": 1, "unit": "periods per year", "description": "Cash-flow periods per year (also the compounding frequency of the discount rate)."},
        },
        {
            "npv": {"unit": "currency", "description": "Net present value at t = 0."},
            "periodic_discount_rate": {"unit": "decimal per period", "description": "rate / periods_per_year actually used."},
            "number_of_periods": {"unit": "count", "description": "Number of cash flows supplied."},
        },
        "npv",
        _RC_NOMINAL_CASHFLOW,
    ),
    "irr": _spec(
        "irr",
        "Internal Rate of Return",
        "Find the periodic rate at which NPV equals zero; flags ambiguous multiple roots.",
        _F_IRR,
        _A_IRR,
        {
            "cash_flows": {"type": "list[number]", "kind": "cash_flow", "required": True, "unit": "currency", "description": "Cash flows per period, first element at t = 0."},
            "periods_per_year": {"type": "integer", "kind": "frequency", "required": False, "default": 1, "unit": "periods per year", "description": "Periods per year used to annualise the periodic IRR."},
            "allow_multiple": {"type": "boolean", "kind": "flag", "required": False, "default": False, "unit": "boolean", "description": "If true, return all roots flagged as ambiguous instead of raising an ambiguity error."},
        },
        {
            "irr_periodic": {"unit": "decimal per period", "description": "Periodic IRR (scalar, or list when allow_multiple=True and several roots exist)."},
            "irr_annual_effective": {"unit": "decimal (effective annual)", "description": "(1 + irr_periodic)^periods_per_year - 1."},
            "irr_annual_nominal": {"unit": "decimal (nominal annual)", "description": "irr_periodic * periods_per_year."},
            "number_of_roots": {"unit": "count", "description": "Number of real roots found."},
            "ambiguous": {"unit": "boolean", "description": "True when more than one real root exists."},
            "ill_conditioned": {"unit": "boolean", "description": "True when any root has a sensitivity indicator below 1e-6 (near-multiple root)."},
            "condition_number": {"unit": "unitless sensitivity indicator", "description": "Single-root case: |dNPV/dr|*|1+r|/sum(|CF_t|x^t)."},
            "condition_numbers": {"unit": "unitless sensitivity indicator (list)", "description": "Multi-root case: one indicator per root."},
        },
        "irr_periodic",
        "Cash flows are per period; the periodic IRR is solved in per-period terms and annualised explicitly "
        "as effective ((1+r)^m - 1) and nominal (r * m) rates. Conventional cash flows use a direct bracket "
        "in r-space (O(periods) per evaluation, no degree limit); non-conventional cash flows use polynomial "
        "root isolation up to 400 periods.",
    ),
    "irr_candidates": _spec(
        "irr_candidates",
        "IRR Candidates",
        "List every real IRR for a cash-flow stream without choosing one, with conditioning diagnostics.",
        _F_IRR_CANDIDATES,
        _A_IRR_CANDIDATES,
        {
            "cash_flows": {"type": "list[number]", "kind": "cash_flow", "required": True, "unit": "currency", "description": "Cash flows per period, first element at t = 0."},
            "periods_per_year": {"type": "integer", "kind": "frequency", "required": False, "default": 1, "unit": "periods per year", "description": "Periods per year used to annualise each root."},
        },
        {
            "roots_periodic": {"unit": "decimal per period (list)", "description": "All real periodic IRRs greater than -1."},
            "roots_annual_effective": {"unit": "decimal, effective annual (list)", "description": "Effective annual values of the roots."},
            "roots_annual_nominal": {"unit": "decimal, nominal annual (list)", "description": "Nominal annual values of the roots."},
            "number_of_roots": {"unit": "count", "description": "Number of real roots."},
            "sign_changes": {"unit": "count", "description": "Sign changes in the non-zero cash flows."},
            "ambiguous": {"unit": "boolean", "description": "True when more than one root exists."},
            "ill_conditioned": {"unit": "boolean", "description": "True when any root has a sensitivity indicator below 1e-6."},
            "condition_numbers": {"unit": "unitless sensitivity indicator (list)", "description": "One conditioning indicator per root (empty when no root exists)."},
        },
        "roots_periodic",
        "Roots are per-period rates; annualisation is explicit (effective and nominal variants are reported). "
        "Non-conventional cash flows above 400 periods are rejected explicitly; use mirr instead.",
    ),
    "mirr": _spec(
        "mirr",
        "Modified Internal Rate of Return",
        "Unique reinvestment-based rate: positive cash flows grow at reinvestment_rate, negative cash flows are financed at finance_rate.",
        _F_MIRR,
        _A_MIRR,
        {
            "cash_flows": {"type": "list[number]", "kind": "cash_flow", "required": True, "unit": "currency", "description": "Cash flows per period, first element at t = 0."},
            "finance_rate": {"type": "number", "kind": "rate", "required": True, "unit": "decimal (nominal annual)", "description": "Rate paid on negative cash flows (financing rate)."},
            "reinvestment_rate": {"type": "number", "kind": "rate", "required": True, "unit": "decimal (nominal annual)", "description": "Rate earned on positive cash flows (reinvestment rate)."},
            "periods_per_year": {"type": "integer", "kind": "frequency", "required": False, "default": 1, "unit": "periods per year", "description": "Periods per year used to convert both rates to periodic rates and annualise the MIRR."},
        },
        {
            "mirr_periodic": {"unit": "decimal per period", "description": "Periodic modified IRR."},
            "mirr_annual_effective": {"unit": "decimal (effective annual)", "description": "(1 + mirr_periodic)^periods_per_year - 1."},
            "mirr_annual_nominal": {"unit": "decimal (nominal annual)", "description": "mirr_periodic * periods_per_year."},
            "pv_negative_cash_flows": {"unit": "currency", "description": "Present value of negative cash flows discounted at finance_rate (negative number)."},
            "fv_positive_cash_flows": {"unit": "currency", "description": "Future value at t = n of positive cash flows compounded at reinvestment_rate."},
            "number_of_periods": {"unit": "count", "description": "len(cash_flows) - 1."},
        },
        "mirr_periodic",
        "finance_rate and reinvestment_rate are nominal annual decimals converted to periodic rates by periods_per_year. "
        "MIRR is unique for any cash-flow stream with both positive and negative flows.",
    ),
    "annuity_pv": _spec(
        "annuity_pv",
        "Present Value of an Annuity",
        "Present value of a level stream of payments (ordinary annuity or annuity due).",
        _F_ANNUITY_PV,
        _A_ANNUITY_PV,
        {
            "payment": {"type": "number", "kind": "money", "required": True, "unit": "currency per period", "description": "Level payment per period."},
            "rate": {"type": "number", "kind": "rate", "required": True, "unit": "decimal (nominal annual)", "description": "Nominal annual discount rate."},
            "years": {"type": "number", "kind": "time", "required": True, "unit": "years", "description": "Number of years (must be > 0)."},
            "compounding_frequency": {"type": "integer", "kind": "frequency", "required": False, "default": 1, "unit": "periods per year", "description": "Payments and compounding periods per year."},
            "timing": {"type": "string", "kind": "choice", "choices": ["end", "begin"], "required": False, "default": "end", "unit": "label", "description": "'end' for ordinary annuity, 'begin' for annuity due."},
        },
        {
            "present_value": {"unit": "currency", "description": "Present value of the annuity."},
            "periodic_rate": {"unit": "decimal per period", "description": "rate / compounding_frequency."},
            "number_of_payments": {"unit": "count", "description": "years * compounding_frequency."},
        },
        "present_value",
        _RC_NOMINAL_FREQUENCY,
    ),
    "annuity_fv": _spec(
        "annuity_fv",
        "Future Value of an Annuity",
        "Future value of a level stream of payments (ordinary annuity or annuity due).",
        _F_ANNUITY_FV,
        _A_ANNUITY_FV,
        {
            "payment": {"type": "number", "kind": "money", "required": True, "unit": "currency per period", "description": "Level payment per period."},
            "rate": {"type": "number", "kind": "rate", "required": True, "unit": "decimal (nominal annual)", "description": "Nominal annual interest rate."},
            "years": {"type": "number", "kind": "time", "required": True, "unit": "years", "description": "Number of years (must be > 0)."},
            "compounding_frequency": {"type": "integer", "kind": "frequency", "required": False, "default": 1, "unit": "periods per year", "description": "Payments and compounding periods per year."},
            "timing": {"type": "string", "kind": "choice", "choices": ["end", "begin"], "required": False, "default": "end", "unit": "label", "description": "'end' for ordinary annuity, 'begin' for annuity due."},
        },
        {
            "future_value": {"unit": "currency", "description": "Future value of the annuity."},
            "periodic_rate": {"unit": "decimal per period", "description": "rate / compounding_frequency."},
            "number_of_payments": {"unit": "count", "description": "years * compounding_frequency."},
        },
        "future_value",
        _RC_NOMINAL_FREQUENCY,
    ),
    "annuity_payment": _spec(
        "annuity_payment",
        "Annuity Payment",
        "Level payment that amortises a loan (present value) or accumulates a sinking fund (future value).",
        _F_ANNUITY_PAYMENT,
        _A_ANNUITY_PAYMENT,
        {
            "rate": {"type": "number", "kind": "rate", "required": True, "unit": "decimal (nominal annual)", "description": "Nominal annual interest rate."},
            "years": {"type": "number", "kind": "time", "required": True, "unit": "years", "description": "Number of years (must be > 0)."},
            "compounding_frequency": {"type": "integer", "kind": "frequency", "required": False, "default": 1, "unit": "periods per year", "description": "Payments and compounding periods per year."},
            "present_value": {"type": "number", "kind": "money", "required": False, "unit": "currency", "description": "Loan principal to amortise (provide exactly one of present_value / future_value)."},
            "future_value": {"type": "number", "kind": "money", "required": False, "unit": "currency", "description": "Target accumulated amount (provide exactly one of present_value / future_value)."},
            "timing": {"type": "string", "kind": "choice", "choices": ["end", "begin"], "required": False, "default": "end", "unit": "label", "description": "'end' for ordinary annuity, 'begin' for annuity due."},
        },
        {
            "payment": {"unit": "currency per period", "description": "Level payment per period."},
            "periodic_rate": {"unit": "decimal per period", "description": "rate / compounding_frequency."},
            "number_of_payments": {"unit": "count", "description": "years * compounding_frequency."},
            "annuity_kind": {"unit": "label", "description": "'loan' when solving from present_value, 'sinking_fund' from future_value."},
        },
        "payment",
        _RC_NOMINAL_FREQUENCY,
    ),
    "perpetuity_pv": _spec(
        "perpetuity_pv",
        "Present Value of a Perpetuity",
        "Present value of a level infinite payment stream.",
        _F_PERPETUITY,
        _A_PERPETUITY,
        {
            "payment": {"type": "number", "kind": "money", "required": True, "unit": "currency per period", "description": "Payment at the end of period 1."},
            "rate": {"type": "number", "kind": "rate", "required": True, "unit": "decimal per period", "description": "Discount rate per payment period (must be > 0)."},
        },
        {"present_value": {"unit": "currency", "description": "Present value of the perpetuity."}},
        "present_value",
        "rate is a decimal discount rate per payment period. It is treated as a nominal annual rate only when payments are annual; divide an annual rate by the number of payments per year yourself.",
    ),
    "growing_perpetuity_pv": _spec(
        "growing_perpetuity_pv",
        "Present Value of a Growing Perpetuity",
        "Present value of an infinite stream growing at a constant rate.",
        _F_GROWING_PERPETUITY,
        _A_GROWING_PERPETUITY,
        {
            "payment": {"type": "number", "kind": "money", "required": True, "unit": "currency per period", "description": "Next payment at the end of period 1."},
            "rate": {"type": "number", "kind": "rate", "required": True, "unit": "decimal per period", "description": "Discount rate per payment period (must exceed growth_rate)."},
            "growth_rate": {"type": "number", "kind": "rate", "required": True, "unit": "decimal per period", "description": "Constant growth rate per payment period."},
        },
        {"present_value": {"unit": "currency", "description": "Present value of the growing perpetuity."}},
        "present_value",
        "rate and growth_rate are decimal rates per payment period; rate must exceed growth_rate.",
    ),
    "ear": _spec(
        "ear",
        "Effective Annual Rate",
        "Convert a nominal annual rate to an effective annual rate.",
        _F_EAR,
        _A_EAR,
        {
            "nominal_rate": {"type": "number", "kind": "rate", "required": True, "unit": "decimal (nominal annual)", "description": "Nominal annual rate."},
            "compounding_frequency": {"type": "integer", "kind": "frequency", "required": False, "default": 1, "unit": "periods per year", "description": "Compounding periods per year (ignored when continuous=True)."},
            "continuous": {"type": "boolean", "kind": "flag", "required": False, "default": False, "unit": "boolean", "description": "If true, use continuous compounding."},
        },
        {
            "effective_annual_rate": {"unit": "decimal (effective annual)", "description": "Effective annual rate."},
            "periodic_rate": {"unit": "decimal per period", "description": "nominal_rate / compounding_frequency (discrete compounding only)."},
        },
        "effective_annual_rate",
        "nominal_rate is a nominal annual decimal rate; EAR is the effective annual rate (compounding frequency independent).",
    ),
}
