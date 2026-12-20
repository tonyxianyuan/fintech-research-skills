"""Financial Calculator: accurate, modular, auditable financial calculations.

Typical use::

    from financial_calculator import Calculator, npv, irr

    envelope = Calculator.calculate("npv", {"cash_flows": [-100, 60, 60], "rate": 0.10})
    value = npv([-100, 60, 60], 0.10)["result"]["npv"]

All functions return the standard JSON-compatible envelope with keys
``calculation``, ``inputs``, ``result``, ``units``, ``formula`` and
``assumptions``. Rates are decimals (8% = 0.08). Percentages are only
converted when the caller explicitly requests ``rate_unit="percent"``.
"""
from __future__ import annotations

from .bond import (
    bond_price,
    bond_ytm,
    convexity,
    current_yield,
    macaulay_duration,
    modified_duration,
)
from .bond_dated import (
    accrued_interest,
    bond_price_on_date,
    bond_ytm_on_date,
    convexity_on_date,
    macaulay_duration_on_date,
    modified_duration_on_date,
)
from .core import (
    AmbiguousSolutionError,
    CalculationError,
    ConvergenceError,
    InputValidationError,
    UndefinedCalculationError,
    percent_to_decimal,
)
from .corporate import after_tax_cost_of_debt, capm, cost_of_equity, wacc
from .portfolio import (
    beta,
    portfolio_return,
    portfolio_variance,
    portfolio_volatility,
    sharpe_ratio,
)
from .ratios import (
    cash_ratio,
    current_ratio,
    debt_to_assets,
    debt_to_equity,
    dividend_yield,
    equity_multiplier,
    ev_ebitda,
    financial_ratios,
    gross_margin,
    interest_coverage,
    net_margin,
    operating_margin,
    pb_ratio,
    pe_ratio,
    peg_ratio,
    ps_ratio,
    quick_ratio,
    roa,
    roe,
)
from .registry import (
    CALCULATIONS,
    CATEGORIES,
    Calculator,
    calculate,
    describe_calculation,
    list_calculations,
    list_specs,
)
from .tvm import (
    annuity_fv,
    annuity_payment,
    annuity_pv,
    ear,
    fv,
    growing_perpetuity_pv,
    irr,
    irr_candidates,
    mirr,
    npv,
    perpetuity_pv,
    pv,
)
from .valuation import dcf, ddm, gordon_growth, terminal_value

__all__ = [
    # core
    "CalculationError",
    "InputValidationError",
    "UndefinedCalculationError",
    "ConvergenceError",
    "AmbiguousSolutionError",
    "percent_to_decimal",
    # registry / unified interface
    "Calculator",
    "calculate",
    "list_calculations",
    "describe_calculation",
    "list_specs",
    "CALCULATIONS",
    "CATEGORIES",
    # time value of money
    "pv",
    "fv",
    "npv",
    "irr",
    "irr_candidates",
    "mirr",
    "annuity_pv",
    "annuity_fv",
    "annuity_payment",
    "perpetuity_pv",
    "growing_perpetuity_pv",
    "ear",
    # corporate finance
    "capm",
    "cost_of_equity",
    "after_tax_cost_of_debt",
    "wacc",
    # investment valuation
    "gordon_growth",
    "terminal_value",
    "dcf",
    "ddm",
    # bond valuation
    "bond_price",
    "bond_ytm",
    "current_yield",
    "macaulay_duration",
    "modified_duration",
    "convexity",
    # date-based bond valuation (settlement between coupon dates)
    "accrued_interest",
    "bond_price_on_date",
    "bond_ytm_on_date",
    "macaulay_duration_on_date",
    "modified_duration_on_date",
    "convexity_on_date",
    # financial ratios
    "gross_margin",
    "operating_margin",
    "net_margin",
    "roa",
    "roe",
    "current_ratio",
    "quick_ratio",
    "cash_ratio",
    "debt_to_equity",
    "debt_to_assets",
    "equity_multiplier",
    "interest_coverage",
    "pe_ratio",
    "pb_ratio",
    "ps_ratio",
    "dividend_yield",
    "ev_ebitda",
    "peg_ratio",
    "financial_ratios",
    # portfolio and risk
    "portfolio_return",
    "portfolio_variance",
    "portfolio_volatility",
    "beta",
    "sharpe_ratio",
]
