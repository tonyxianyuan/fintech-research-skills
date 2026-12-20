"""Investment valuation: Gordon growth, terminal value, DCF and DDM.

Rate conventions
----------------
All rates are effective annual decimals (8% -> 0.08). Cash flows are
annual and occur at the end of each year (t = 1..n). No mid-year
convention, taxes or financing side effects are modelled; free cash flows
are assumed to be unlevered (FCFF) when deriving enterprise value.
"""
from __future__ import annotations

from .core import (
    InputValidationError,
    UndefinedCalculationError,
    as_bool,
    as_choice,
    as_number,
    as_vector,
    clean_float,
    make_result,
    require_nonnegative,
    require_positive,
    require_rate,
    safe_pow,
)

_TERMINAL_METHODS = ("gordon", "exit_multiple")

_F_GORDON = "P0 = D1 / (r - g)"
_A_GORDON = [
    "D1 is the expected dividend one period ahead; dividends grow at g forever.",
    "required_return and growth_rate are effective annual decimals; required_return must exceed growth_rate.",
    "The model assumes a constant perpetual growth rate and a constant discount rate.",
]

_F_TV = "Gordon: TV_n = CF_n * (1 + g) / (r - g); Exit multiple: TV_n = metric_n * exit_multiple"
_A_TV = [
    "The terminal value is measured at the end of the final forecast period n (not discounted to t = 0).",
    "Gordon method: last_cash_flow is CF_n; the next-period cash flow is CF_n * (1 + g); discount_rate must exceed growth_rate.",
    "Exit multiple method: terminal_metric is the period-n metric (for example EBITDA) and exit_multiple is applied to it.",
    "Rates are effective annual decimals.",
]

_F_DCF = (
    "EV = sum_{t=1}^{n} FCF_t / (1 + r)^t + TV_n / (1 + r)^n; "
    "with mid_year_convention=True use exponents t - 0.5 and n - 0.5; Equity = EV - net_debt"
)
_A_DCF = [
    "free_cash_flows are unlevered annual cash flows for t = 1..n, occurring at each year end unless mid_year_convention=True.",
    "discount_rate is an effective annual decimal rate (typically WACC); no mid-year convention is applied unless requested.",
    "mid_year_convention=True shifts every cash flow, including the terminal value, half a period earlier: explicit flows are discounted at t - 0.5 and the terminal value at n - 0.5.",
    "Exactly one terminal method is used: Gordon growth (terminal_growth_rate) or exit multiple (exit_multiple with terminal_metric).",
    "Gordon growth requires discount_rate > terminal_growth_rate; growth is applied to the final forecast cash flow.",
    "enterprise_value = PV(explicit cash flows) + PV(terminal value); equity_value = enterprise_value - net_debt (net_debt may be negative for net cash).",
    "value_per_share is reported only when shares_outstanding is supplied; no control premium, synergies or dilution adjustments are made.",
]

_F_DDM = (
    "P0 = sum_{t=1}^{n} D_t / (1 + r)^t + [D_n * (1 + g) / (r - g)] / (1 + r)^n; "
    "with mid_year_convention=True use exponents t - 0.5 and n - 0.5"
)
_A_DDM = [
    "dividends are expected annual dividends per share for t = 1..n; the terminal value uses Gordon growth from year n onward.",
    "required_return and terminal_growth_rate are effective annual decimals; required_return must exceed terminal_growth_rate.",
    "This is a multi-stage dividend discount model with a single constant-growth terminal stage.",
    "mid_year_convention=True shifts every dividend and the terminal value half a period earlier (exponents t - 0.5 and n - 0.5).",
]


def gordon_growth(dividend_next_period, required_return, growth_rate):
    """Gordon growth model: value of a constant-growth perpetuity."""
    d1 = require_nonnegative("dividend_next_period", dividend_next_period)
    r = require_rate("required_return", required_return)
    g = require_rate("growth_rate", growth_rate)
    if r <= g:
        raise UndefinedCalculationError(
            f"Gordon growth requires required_return > growth_rate, got {r} and {g}.",
            hint="When growth is at least the discount rate the model value is infinite or undefined.",
        )
    value = d1 / (r - g)
    return make_result(
        "gordon_growth",
        {"dividend_next_period": d1, "required_return": r, "growth_rate": g},
        {"value_per_share": clean_float(value)},
        {"value_per_share": "currency per share"},
        _F_GORDON,
        _A_GORDON,
    )


def terminal_value(
    last_cash_flow,
    discount_rate,
    method="gordon",
    growth_rate=None,
    exit_multiple=None,
    metric=None,
):
    """Terminal value at the end of the forecast period."""
    method_value = as_choice("method", method, _TERMINAL_METHODS)
    r = require_rate("discount_rate", discount_rate)
    if method_value == "gordon":
        if growth_rate is None:
            raise InputValidationError("Method 'gordon' requires growth_rate.")
        if exit_multiple is not None or metric is not None:
            raise InputValidationError(
                "Method 'gordon' does not accept exit_multiple or metric.",
                hint="Use method='exit_multiple' with exit_multiple and metric for a multiple-based terminal value.",
            )
        last = as_number("last_cash_flow", last_cash_flow)
        g = require_rate("growth_rate", growth_rate)
        if r <= g:
            raise UndefinedCalculationError(
                f"Gordon terminal value requires discount_rate > growth_rate, got {r} and {g}."
            )
        next_flow = last * (1.0 + g)
        tv = next_flow / (r - g)
        return make_result(
            "terminal_value",
            {
                "method": "gordon",
                "last_cash_flow": last,
                "discount_rate": r,
                "growth_rate": g,
            },
            {"terminal_value": clean_float(tv), "next_period_cash_flow": clean_float(next_flow)},
            {"terminal_value": "currency", "next_period_cash_flow": "currency"},
            _F_TV,
            _A_TV,
        )
    if exit_multiple is None or metric is None:
        raise InputValidationError(
            "Method 'exit_multiple' requires both exit_multiple and metric.",
            details={"missing": [name for name, value in (("exit_multiple", exit_multiple), ("metric", metric)) if value is None]},
        )
    if growth_rate is not None:
        raise InputValidationError("Method 'exit_multiple' does not accept growth_rate.")
    multiple = require_positive("exit_multiple", exit_multiple)
    metric_value = as_number("metric", metric)
    tv = metric_value * multiple
    return make_result(
        "terminal_value",
        {
            "method": "exit_multiple",
            "last_cash_flow": as_number("last_cash_flow", last_cash_flow),
            "discount_rate": r,
            "exit_multiple": multiple,
            "metric": metric_value,
        },
        {"terminal_value": clean_float(tv)},
        {"terminal_value": "currency"},
        _F_TV,
        _A_TV,
    )


def dcf(
    free_cash_flows,
    discount_rate,
    terminal_growth_rate=None,
    exit_multiple=None,
    terminal_metric=None,
    net_debt=0.0,
    shares_outstanding=None,
    mid_year_convention=False,
):
    """Discounted cash flow valuation (enterprise and equity value)."""
    flows = as_vector("free_cash_flows", free_cash_flows, min_length=1)
    r = require_rate("discount_rate", discount_rate)
    mid_year = as_bool("mid_year_convention", mid_year_convention)
    has_gordon = terminal_growth_rate is not None
    has_exit = exit_multiple is not None or terminal_metric is not None
    if has_gordon and has_exit:
        raise InputValidationError(
            "Provide exactly one terminal method: terminal_growth_rate (Gordon) or exit_multiple with terminal_metric."
        )
    if not has_gordon and not has_exit:
        raise InputValidationError(
            "A terminal method is required: provide terminal_growth_rate (Gordon) or exit_multiple with terminal_metric."
        )

    n = len(flows)
    shift = 0.5 if mid_year else 0.0
    pv_explicit = 0.0
    for t, flow in enumerate(flows, start=1):
        pv_explicit += flow / safe_pow(1.0 + r, t - shift, context="DCF discounting")

    inputs = {
        "free_cash_flows": flows,
        "discount_rate": r,
        "terminal_growth_rate": None,
        "exit_multiple": None,
        "terminal_metric": None,
        "net_debt": as_number("net_debt", net_debt),
        "shares_outstanding": None,
        "mid_year_convention": mid_year,
    }
    if has_gordon:
        g = require_rate("terminal_growth_rate", terminal_growth_rate)
        if r <= g:
            raise UndefinedCalculationError(
                f"Gordon terminal value requires discount_rate > terminal_growth_rate, got {r} and {g}."
            )
        next_flow = flows[-1] * (1.0 + g)
        tv = next_flow / (r - g)
        inputs["terminal_growth_rate"] = g
        method = "gordon"
    else:
        if exit_multiple is None or terminal_metric is None:
            raise InputValidationError(
                "Exit multiple terminal value requires both exit_multiple and terminal_metric.",
                details={"missing": [name for name, value in (("exit_multiple", exit_multiple), ("terminal_metric", terminal_metric)) if value is None]},
            )
        multiple = require_positive("exit_multiple", exit_multiple)
        metric_value = as_number("terminal_metric", terminal_metric)
        tv = metric_value * multiple
        inputs["exit_multiple"] = multiple
        inputs["terminal_metric"] = metric_value
        method = "exit_multiple"

    discount_terminal = safe_pow(1.0 + r, n - shift, context="DCF terminal value discounting")
    pv_tv = tv / discount_terminal
    enterprise_value = pv_explicit + pv_tv
    net_debt_value = inputs["net_debt"]
    equity_value = enterprise_value - net_debt_value

    result = {
        "pv_explicit_cash_flows": clean_float(pv_explicit),
        "terminal_value": clean_float(tv),
        "pv_terminal_value": clean_float(pv_tv),
        "enterprise_value": clean_float(enterprise_value),
        "equity_value": clean_float(equity_value),
        "terminal_method": method,
    }
    units = {
        "pv_explicit_cash_flows": "currency",
        "terminal_value": "currency",
        "pv_terminal_value": "currency",
        "enterprise_value": "currency",
        "equity_value": "currency",
        "terminal_method": "label",
    }
    assumptions = list(_A_DCF)
    if mid_year:
        assumptions.append(
            "Mid-year convention is active: explicit cash flows are discounted at exponents t - 0.5 and the terminal value at n - 0.5."
        )
    if shares_outstanding is not None:
        shares = require_positive("shares_outstanding", shares_outstanding)
        inputs["shares_outstanding"] = shares
        result["value_per_share"] = clean_float(equity_value / shares)
        units["value_per_share"] = "currency per share"

    return make_result("dcf", inputs, result, units, _F_DCF, assumptions)


def ddm(dividends, required_return, terminal_growth_rate, mid_year_convention=False):
    """Multi-stage dividend discount model with a Gordon terminal stage."""
    flows = as_vector("dividends", dividends, min_length=1, nonnegative=True)
    r = require_rate("required_return", required_return)
    g = require_rate("terminal_growth_rate", terminal_growth_rate)
    mid_year = as_bool("mid_year_convention", mid_year_convention)
    if r <= g:
        raise UndefinedCalculationError(
            f"DDM requires required_return > terminal_growth_rate, got {r} and {g}."
        )
    n = len(flows)
    shift = 0.5 if mid_year else 0.0
    pv_explicit = 0.0
    for t, dividend in enumerate(flows, start=1):
        pv_explicit += dividend / safe_pow(1.0 + r, t - shift, context="DDM discounting")
    tv = flows[-1] * (1.0 + g) / (r - g)
    pv_tv = tv / safe_pow(1.0 + r, n - shift, context="DDM terminal value discounting")
    value = pv_explicit + pv_tv
    assumptions = list(_A_DDM)
    if mid_year:
        assumptions.append(
            "Mid-year convention is active: dividends are discounted at exponents t - 0.5 and the terminal value at n - 0.5."
        )
    return make_result(
        "ddm",
        {
            "dividends": flows,
            "required_return": r,
            "terminal_growth_rate": g,
            "mid_year_convention": mid_year,
        },
        {
            "value_per_share": clean_float(value),
            "pv_explicit_dividends": clean_float(pv_explicit),
            "terminal_value": clean_float(tv),
            "pv_terminal_value": clean_float(pv_tv),
        },
        {
            "value_per_share": "currency per share",
            "pv_explicit_dividends": "currency per share",
            "terminal_value": "currency per share",
            "pv_terminal_value": "currency per share",
        },
        _F_DDM,
        assumptions,
    )


SPECS = {
    "gordon_growth": {
        "name": "gordon_growth",
        "category": "investment_valuation",
        "title": "Gordon Growth Model",
        "description": "Value a share as the present value of a constant-growth dividend perpetuity.",
        "formula": _F_GORDON,
        "rate_convention": "required_return and growth_rate are effective annual decimals; required_return > growth_rate.",
        "parameters": {
            "dividend_next_period": {"type": "number", "kind": "money", "required": True, "unit": "currency per share", "description": "Expected dividend next period (D1)."},
            "required_return": {"type": "number", "kind": "rate", "required": True, "unit": "decimal (effective annual)", "description": "Required rate of return r."},
            "growth_rate": {"type": "number", "kind": "rate", "required": True, "unit": "decimal (annual)", "description": "Constant dividend growth rate g (must be below r)."},
        },
        "outputs": {"value_per_share": {"unit": "currency per share", "description": "Estimated value per share."}},
        "assumptions": _A_GORDON,
        "primary_output": "value_per_share",
    },
    "terminal_value": {
        "name": "terminal_value",
        "category": "investment_valuation",
        "title": "Terminal Value",
        "description": "Terminal value at the end of the forecast period via Gordon growth or an exit multiple.",
        "formula": _F_TV,
        "rate_convention": "discount_rate and growth_rate are effective annual decimals.",
        "parameters": {
            "last_cash_flow": {"type": "number", "kind": "money", "required": True, "unit": "currency", "description": "Final forecast period cash flow CF_n (Gordon) or any finite value (ignored by exit multiple)."},
            "discount_rate": {"type": "number", "kind": "rate", "required": True, "unit": "decimal (effective annual)", "description": "Discount rate r."},
            "method": {"type": "string", "kind": "choice", "choices": list(_TERMINAL_METHODS), "required": False, "default": "gordon", "unit": "label", "description": "'gordon' or 'exit_multiple'."},
            "growth_rate": {"type": "number", "kind": "rate", "required": False, "unit": "decimal (annual)", "description": "Gordon method: perpetual growth rate g (must be below discount_rate)."},
            "exit_multiple": {"type": "number", "kind": "multiple", "required": False, "unit": "multiple (x)", "description": "Exit multiple method: multiple applied to metric (must be > 0)."},
            "metric": {"type": "number", "kind": "money", "required": False, "unit": "currency", "description": "Exit multiple method: period-n metric such as EBITDA."},
        },
        "outputs": {
            "terminal_value": {"unit": "currency", "description": "Terminal value at the end of period n."},
            "next_period_cash_flow": {"unit": "currency", "description": "Gordon method: CF_n * (1 + g)."},
        },
        "assumptions": _A_TV,
        "primary_output": "terminal_value",
    },
    "dcf": {
        "name": "dcf",
        "category": "investment_valuation",
        "title": "Discounted Cash Flow Valuation",
        "description": "Enterprise and equity value from explicit free cash flows plus a terminal value.",
        "formula": _F_DCF,
        "rate_convention": "discount_rate and terminal_growth_rate are effective annual decimals; cash flows are annual, end-of-year.",
        "parameters": {
            "free_cash_flows": {"type": "list[number]", "kind": "cash_flow", "required": True, "unit": "currency", "description": "Unlevered free cash flows for t = 1..n."},
            "discount_rate": {"type": "number", "kind": "rate", "required": True, "unit": "decimal (effective annual)", "description": "Discount rate, typically WACC."},
            "terminal_growth_rate": {"type": "number", "kind": "rate", "required": False, "unit": "decimal (annual)", "description": "Gordon terminal growth rate g (< discount_rate)."},
            "exit_multiple": {"type": "number", "kind": "multiple", "required": False, "unit": "multiple (x)", "description": "Exit multiple applied to terminal_metric (> 0)."},
            "terminal_metric": {"type": "number", "kind": "money", "required": False, "unit": "currency", "description": "Final-year metric for the exit multiple method."},
            "net_debt": {"type": "number", "kind": "money", "required": False, "default": 0.0, "unit": "currency", "description": "Total debt minus cash; subtracted from enterprise value (negative for net cash)."},
            "shares_outstanding": {"type": "number", "kind": "shares", "required": False, "unit": "shares", "description": "Shares outstanding for per-share value (> 0)."},
            "mid_year_convention": {"type": "boolean", "kind": "flag", "required": False, "default": False, "unit": "boolean", "description": "If true, discount explicit cash flows at t - 0.5 and the terminal value at n - 0.5 (all flows shifted half a year earlier)."},
        },
        "outputs": {
            "pv_explicit_cash_flows": {"unit": "currency", "description": "PV of explicit forecast cash flows."},
            "terminal_value": {"unit": "currency", "description": "Undiscounted terminal value at t = n."},
            "pv_terminal_value": {"unit": "currency", "description": "PV of the terminal value."},
            "enterprise_value": {"unit": "currency", "description": "PV of explicit cash flows plus PV of terminal value."},
            "equity_value": {"unit": "currency", "description": "Enterprise value minus net debt."},
            "value_per_share": {"unit": "currency per share", "description": "Equity value / shares (only when shares_outstanding is supplied)."},
            "terminal_method": {"unit": "label", "description": "'gordon' or 'exit_multiple'."},
        },
        "assumptions": _A_DCF,
        "primary_output": "enterprise_value",
    },
    "ddm": {
        "name": "ddm",
        "category": "investment_valuation",
        "title": "Dividend Discount Model",
        "description": "Multi-stage DDM: explicit dividends plus a Gordon-growth terminal value.",
        "formula": _F_DDM,
        "rate_convention": "required_return and terminal_growth_rate are effective annual decimals; required_return > terminal_growth_rate.",
        "parameters": {
            "dividends": {"type": "list[number]", "kind": "cash_flow", "required": True, "unit": "currency per share", "description": "Expected dividends per share for t = 1..n (non-negative)."},
            "required_return": {"type": "number", "kind": "rate", "required": True, "unit": "decimal (effective annual)", "description": "Required rate of return r."},
            "terminal_growth_rate": {"type": "number", "kind": "rate", "required": True, "unit": "decimal (annual)", "description": "Perpetual growth rate after year n (must be below required_return)."},
            "mid_year_convention": {"type": "boolean", "kind": "flag", "required": False, "default": False, "unit": "boolean", "description": "If true, discount dividends at t - 0.5 and the terminal value at n - 0.5."},
        },
        "outputs": {
            "value_per_share": {"unit": "currency per share", "description": "Estimated value per share."},
            "pv_explicit_dividends": {"unit": "currency per share", "description": "PV of explicit dividends."},
            "terminal_value": {"unit": "currency per share", "description": "Terminal value at t = n."},
            "pv_terminal_value": {"unit": "currency per share", "description": "PV of the terminal value."},
        },
        "assumptions": _A_DDM,
        "primary_output": "value_per_share",
    },
}
