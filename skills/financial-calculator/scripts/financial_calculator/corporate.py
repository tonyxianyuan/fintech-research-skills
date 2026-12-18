"""Corporate finance calculations: CAPM, cost of equity, cost of debt, WACC.

Rate conventions
----------------
All rates are effective annual decimals (8% -> 0.08) unless stated
otherwise. The CAPM and WACC operate on annual rates; no intra-year
compounding is applied.
"""
from __future__ import annotations

from .core import (
    InputValidationError,
    as_choice,
    as_number,
    clean_float,
    make_result,
    require_fraction,
    require_nonnegative,
    require_positive,
    require_rate,
)

_METHODS = ("capm", "dividend_growth", "bond_yield_plus_premium")

_F_CAPM = "Re = Rf + beta * (Rm - Rf), where market_risk_premium = Rm - Rf"
_A_CAPM = [
    "risk_free_rate, market_risk_premium and the resulting cost of equity are effective annual decimal rates.",
    "beta is the sensitivity of the stock to the market portfolio; negative betas are mathematically allowed.",
    "The model is a single-period equilibrium model: no taxes, transaction costs or firm-specific risk premium.",
]

_F_COE = (
    "CAPM: Re = Rf + beta * MRP; Dividend growth: Re = D1 / P0 + g; "
    "Bond yield plus premium: Re = pre-tax cost of debt + risk premium"
)
_A_COE = [
    "The method parameter selects the model; only the parameters required by that method are used.",
    "All rates are effective annual decimal rates; dividend_per_share is the expected next dividend D1.",
    "Dividend growth method assumes a constant growth rate g < Re (otherwise the result is not meaningful).",
]

_F_ATCD = "After-tax cost of debt = Rd * (1 - tax_rate)"
_A_ATCD = [
    "cost_of_debt is the pre-tax effective annual decimal yield on debt.",
    "tax_rate is the marginal corporate tax rate as a decimal fraction in [0, 1].",
    "Interest tax shields are assumed to be fully usable in the year incurred.",
]

_F_WACC = "WACC = (E/V) * Re + (D/V) * Rd * (1 - tax_rate), where V = E + D"
_A_WACC = [
    "equity_value and debt_value are market values in the same currency; V = E + D must be positive.",
    "cost_of_equity and cost_of_debt are effective annual decimal rates; cost_of_debt is pre-tax.",
    "tax_rate is the marginal corporate tax rate in [0, 1] and is applied only to the cost of debt.",
    "Preferred equity, leases and other hybrid claims are assumed to be included in debt or equity by the caller.",
]


def capm(risk_free_rate, beta, market_risk_premium):
    """Capital Asset Pricing Model."""
    rf = require_rate("risk_free_rate", risk_free_rate)
    beta_value = as_number("beta", beta)
    mrp = require_rate("market_risk_premium", market_risk_premium)
    cost = rf + beta_value * mrp
    return make_result(
        "capm",
        {"risk_free_rate": rf, "beta": beta_value, "market_risk_premium": mrp},
        {"cost_of_equity": clean_float(cost)},
        {"cost_of_equity": "decimal (effective annual)"},
        _F_CAPM,
        _A_CAPM,
    )


def cost_of_equity(
    method="capm",
    risk_free_rate=None,
    beta=None,
    market_risk_premium=None,
    dividend_per_share=None,
    price=None,
    growth_rate=None,
    bond_yield=None,
    risk_premium=None,
):
    """Cost of equity under an explicitly selected method."""
    method_value = as_choice("method", method, _METHODS)
    if method_value == "capm":
        missing = [
            name
            for name, value in (
                ("risk_free_rate", risk_free_rate),
                ("beta", beta),
                ("market_risk_premium", market_risk_premium),
            )
            if value is None
        ]
        if missing:
            raise InputValidationError(
                f"Method 'capm' requires parameters {missing}.",
                details={"missing": missing},
            )
        envelope = capm(risk_free_rate, beta, market_risk_premium)
        result = {"cost_of_equity": envelope["result"]["cost_of_equity"], "method": "capm"}
        inputs = {
            "method": "capm",
            "risk_free_rate": envelope["inputs"]["risk_free_rate"],
            "beta": envelope["inputs"]["beta"],
            "market_risk_premium": envelope["inputs"]["market_risk_premium"],
        }
    elif method_value == "dividend_growth":
        missing = [
            name
            for name, value in (
                ("dividend_per_share", dividend_per_share),
                ("price", price),
                ("growth_rate", growth_rate),
            )
            if value is None
        ]
        if missing:
            raise InputValidationError(
                f"Method 'dividend_growth' requires parameters {missing}.",
                details={"missing": missing},
            )
        d1 = as_number("dividend_per_share", dividend_per_share)
        p0 = require_positive("price", price)
        g = require_rate("growth_rate", growth_rate)
        cost = d1 / p0 + g
        result = {"cost_of_equity": clean_float(cost), "method": "dividend_growth"}
        inputs = {
            "method": "dividend_growth",
            "dividend_per_share": d1,
            "price": p0,
            "growth_rate": g,
        }
    else:
        missing = [
            name
            for name, value in (
                ("bond_yield", bond_yield),
                ("risk_premium", risk_premium),
            )
            if value is None
        ]
        if missing:
            raise InputValidationError(
                f"Method 'bond_yield_plus_premium' requires parameters {missing}.",
                details={"missing": missing},
            )
        y = require_rate("bond_yield", bond_yield)
        premium = require_rate("risk_premium", risk_premium)
        cost = y + premium
        result = {"cost_of_equity": clean_float(cost), "method": "bond_yield_plus_premium"}
        inputs = {"method": "bond_yield_plus_premium", "bond_yield": y, "risk_premium": premium}

    return make_result(
        "cost_of_equity",
        inputs,
        result,
        {"cost_of_equity": "decimal (effective annual)", "method": "label"},
        _F_COE,
        _A_COE,
    )


def after_tax_cost_of_debt(cost_of_debt, tax_rate):
    """After-tax cost of debt."""
    rd = require_rate("cost_of_debt", cost_of_debt)
    tax = require_fraction("tax_rate", tax_rate)
    value = rd * (1.0 - tax)
    return make_result(
        "after_tax_cost_of_debt",
        {"cost_of_debt": rd, "tax_rate": tax},
        {"after_tax_cost_of_debt": clean_float(value)},
        {"after_tax_cost_of_debt": "decimal (effective annual)"},
        _F_ATCD,
        _A_ATCD,
    )


def wacc(equity_value, debt_value, cost_of_equity, cost_of_debt, tax_rate):
    """Weighted average cost of capital."""
    equity = require_nonnegative("equity_value", equity_value)
    debt = require_nonnegative("debt_value", debt_value)
    total = equity + debt
    if total <= 0.0:
        raise InputValidationError(
            "equity_value + debt_value must be strictly positive.",
            details={"equity_value": equity, "debt_value": debt},
        )
    re = require_rate("cost_of_equity", cost_of_equity)
    rd = require_rate("cost_of_debt", cost_of_debt)
    tax = require_fraction("tax_rate", tax_rate)
    weight_equity = equity / total
    weight_debt = debt / total
    after_tax_rd = rd * (1.0 - tax)
    value = weight_equity * re + weight_debt * after_tax_rd
    return make_result(
        "wacc",
        {
            "equity_value": equity,
            "debt_value": debt,
            "cost_of_equity": re,
            "cost_of_debt": rd,
            "tax_rate": tax,
        },
        {
            "wacc": clean_float(value),
            "equity_weight": weight_equity,
            "debt_weight": weight_debt,
            "after_tax_cost_of_debt": clean_float(after_tax_rd),
        },
        {
            "wacc": "decimal (effective annual)",
            "equity_weight": "decimal fraction",
            "debt_weight": "decimal fraction",
            "after_tax_cost_of_debt": "decimal (effective annual)",
        },
        _F_WACC,
        _A_WACC,
    )


SPECS = {
    "capm": {
        "name": "capm",
        "category": "corporate_finance",
        "title": "Capital Asset Pricing Model",
        "description": "Expected return on equity from risk-free rate, beta and market risk premium.",
        "formula": _F_CAPM,
        "rate_convention": "All rates are effective annual decimals; no intra-year compounding.",
        "parameters": {
            "risk_free_rate": {"type": "number", "kind": "rate", "required": True, "unit": "decimal (effective annual)", "description": "Risk-free rate."},
            "beta": {"type": "number", "kind": "number", "required": True, "unit": "unitless", "description": "Equity beta relative to the market portfolio."},
            "market_risk_premium": {"type": "number", "kind": "rate", "required": True, "unit": "decimal (effective annual)", "description": "Expected market return minus risk-free rate."},
        },
        "outputs": {"cost_of_equity": {"unit": "decimal (effective annual)", "description": "Required return on equity."}},
        "assumptions": _A_CAPM,
        "primary_output": "cost_of_equity",
    },
    "cost_of_equity": {
        "name": "cost_of_equity",
        "category": "corporate_finance",
        "title": "Cost of Equity",
        "description": "Cost of equity via CAPM, dividend growth, or bond yield plus risk premium.",
        "formula": _F_COE,
        "rate_convention": "All rates are effective annual decimals.",
        "parameters": {
            "method": {"type": "string", "kind": "choice", "choices": list(_METHODS), "required": False, "default": "capm", "unit": "label", "description": "Model: 'capm', 'dividend_growth' or 'bond_yield_plus_premium'."},
            "risk_free_rate": {"type": "number", "kind": "rate", "required": False, "unit": "decimal (effective annual)", "description": "CAPM: risk-free rate."},
            "beta": {"type": "number", "kind": "number", "required": False, "unit": "unitless", "description": "CAPM: equity beta."},
            "market_risk_premium": {"type": "number", "kind": "rate", "required": False, "unit": "decimal (effective annual)", "description": "CAPM: market risk premium."},
            "dividend_per_share": {"type": "number", "kind": "money", "required": False, "unit": "currency per share", "description": "Dividend growth: expected next dividend D1."},
            "price": {"type": "number", "kind": "money", "required": False, "unit": "currency per share", "description": "Dividend growth: current share price P0."},
            "growth_rate": {"type": "number", "kind": "rate", "required": False, "unit": "decimal (annual)", "description": "Dividend growth: expected dividend growth rate."},
            "bond_yield": {"type": "number", "kind": "rate", "required": False, "unit": "decimal (annual)", "description": "Bond yield plus premium: pre-tax cost of debt."},
            "risk_premium": {"type": "number", "kind": "rate", "required": False, "unit": "decimal (annual)", "description": "Bond yield plus premium: equity risk premium over debt."},
        },
        "outputs": {
            "cost_of_equity": {"unit": "decimal (effective annual)", "description": "Estimated cost of equity."},
            "method": {"unit": "label", "description": "Method used."},
        },
        "assumptions": _A_COE,
        "primary_output": "cost_of_equity",
    },
    "after_tax_cost_of_debt": {
        "name": "after_tax_cost_of_debt",
        "category": "corporate_finance",
        "title": "After-tax Cost of Debt",
        "description": "Pre-tax debt cost adjusted for the interest tax shield.",
        "formula": _F_ATCD,
        "rate_convention": "cost_of_debt is an effective annual decimal; tax_rate is a decimal fraction in [0, 1].",
        "parameters": {
            "cost_of_debt": {"type": "number", "kind": "rate", "required": True, "unit": "decimal (effective annual)", "description": "Pre-tax cost of debt."},
            "tax_rate": {"type": "number", "kind": "fraction", "required": True, "unit": "decimal fraction", "description": "Marginal corporate tax rate in [0, 1]."},
        },
        "outputs": {"after_tax_cost_of_debt": {"unit": "decimal (effective annual)", "description": "After-tax cost of debt."}},
        "assumptions": _A_ATCD,
        "primary_output": "after_tax_cost_of_debt",
    },
    "wacc": {
        "name": "wacc",
        "category": "corporate_finance",
        "title": "Weighted Average Cost of Capital",
        "description": "Market-value weighted average of after-tax debt cost and equity cost.",
        "formula": _F_WACC,
        "rate_convention": "All rates are effective annual decimals; weights are derived from market values.",
        "parameters": {
            "equity_value": {"type": "number", "kind": "money", "required": True, "unit": "currency", "description": "Market value of equity."},
            "debt_value": {"type": "number", "kind": "money", "required": True, "unit": "currency", "description": "Market value of debt."},
            "cost_of_equity": {"type": "number", "kind": "rate", "required": True, "unit": "decimal (effective annual)", "description": "Cost of equity."},
            "cost_of_debt": {"type": "number", "kind": "rate", "required": True, "unit": "decimal (effective annual)", "description": "Pre-tax cost of debt."},
            "tax_rate": {"type": "number", "kind": "fraction", "required": True, "unit": "decimal fraction", "description": "Marginal corporate tax rate in [0, 1]."},
        },
        "outputs": {
            "wacc": {"unit": "decimal (effective annual)", "description": "Weighted average cost of capital."},
            "equity_weight": {"unit": "decimal fraction", "description": "E / (E + D)."},
            "debt_weight": {"unit": "decimal fraction", "description": "D / (E + D)."},
            "after_tax_cost_of_debt": {"unit": "decimal (effective annual)", "description": "Rd * (1 - tax_rate)."},
        },
        "assumptions": _A_WACC,
        "primary_output": "wacc",
    },
}
