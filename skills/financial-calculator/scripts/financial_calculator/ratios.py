"""Financial ratio calculations: profitability, liquidity, leverage, market.

All ratios are returned as decimal fractions (a gross margin of 0.40 means
40%). Inputs are accounting or market amounts in a single consistent
currency; no currency conversion is performed. Denominators that are zero
or negative where a positive denominator is economically required raise
an explicit error instead of returning a misleading number.
"""
from __future__ import annotations

from .core import (
    CalculationError,
    InputValidationError,
    as_number,
    clean_float,
    make_result,
    require_nonnegative,
    require_positive,
    require_rate,
)

_UNIT = {"value": "ratio (decimal)"}


def _compute(calculation, value, inputs, formula, assumptions):
    return make_result(calculation, inputs, {"value": clean_float(value)}, dict(_UNIT), formula, assumptions)


def _require_positive_with_hint(name, value, message=None):
    number = as_number(name, value)
    if number <= 0.0:
        raise InputValidationError(
            message or f"Parameter '{name}' must be strictly positive, got {number}.",
            details={"parameter": name, "value": number},
        )
    return number


# ---------------------------------------------------------------------------
# Profitability ratios
# ---------------------------------------------------------------------------

_F_GROSS_MARGIN = "Gross margin = (Revenue - Cost of goods sold) / Revenue"
_A_GROSS_MARGIN = ["Revenue must be positive; cost of goods sold is a positive expense for a normal company but may exceed revenue."]


def gross_margin(revenue, cost_of_goods_sold):
    rev = require_positive("revenue", revenue)
    cogs = as_number("cost_of_goods_sold", cost_of_goods_sold)
    return _compute(
        "gross_margin",
        (rev - cogs) / rev,
        {"revenue": rev, "cost_of_goods_sold": cogs},
        _F_GROSS_MARGIN,
        _A_GROSS_MARGIN,
    )


_F_OPERATING_MARGIN = "Operating margin = Operating income / Revenue"
_A_OPERATING_MARGIN = ["Revenue must be positive; operating income may be negative."]


def operating_margin(revenue, operating_income):
    rev = require_positive("revenue", revenue)
    income = as_number("operating_income", operating_income)
    return _compute(
        "operating_margin",
        income / rev,
        {"revenue": rev, "operating_income": income},
        _F_OPERATING_MARGIN,
        _A_OPERATING_MARGIN,
    )


_F_NET_MARGIN = "Net margin = Net income / Revenue"
_A_NET_MARGIN = ["Revenue must be positive; net income may be negative."]


def net_margin(revenue, net_income):
    rev = require_positive("revenue", revenue)
    income = as_number("net_income", net_income)
    return _compute(
        "net_margin",
        income / rev,
        {"revenue": rev, "net_income": income},
        _F_NET_MARGIN,
        _A_NET_MARGIN,
    )


_F_ROA = "ROA = Net income / Total assets"
_A_ROA = ["Total assets must be positive; net income may be negative.", "ROA uses average assets only if the caller supplies the average as total_assets."]


def roa(net_income, total_assets):
    income = as_number("net_income", net_income)
    assets = require_positive("total_assets", total_assets)
    return _compute("roa", income / assets, {"net_income": income, "total_assets": assets}, _F_ROA, _A_ROA)


_F_ROE = "ROE = Net income / Shareholders' equity"
_A_ROE = [
    "Shareholders' equity must be positive; ROE is not meaningful with zero or negative book equity.",
    "ROE uses ending equity unless the caller supplies average equity as shareholders_equity.",
]


def roe(net_income, shareholders_equity):
    income = as_number("net_income", net_income)
    equity = _require_positive_with_hint(
        "shareholders_equity",
        shareholders_equity,
        "ROE requires positive shareholders_equity; it is not meaningful with zero or negative equity.",
    )
    return _compute("roe", income / equity, {"net_income": income, "shareholders_equity": equity}, _F_ROE, _A_ROE)


# ---------------------------------------------------------------------------
# Liquidity ratios
# ---------------------------------------------------------------------------

_F_CURRENT_RATIO = "Current ratio = Current assets / Current liabilities"
_A_CURRENT_RATIO = ["Current liabilities must be positive; current assets may be any finite amount."]


def current_ratio(current_assets, current_liabilities):
    assets = as_number("current_assets", current_assets)
    liabilities = require_positive("current_liabilities", current_liabilities)
    return _compute(
        "current_ratio",
        assets / liabilities,
        {"current_assets": assets, "current_liabilities": liabilities},
        _F_CURRENT_RATIO,
        _A_CURRENT_RATIO,
    )


_F_QUICK_RATIO = "Quick ratio = (Current assets - Inventory) / Current liabilities"
_A_QUICK_RATIO = [
    "Current liabilities must be positive.",
    "Inventory is subtracted from current assets; prepaid expenses are not removed in this definition.",
]


def quick_ratio(current_assets, inventory, current_liabilities):
    assets = as_number("current_assets", current_assets)
    inv = require_nonnegative("inventory", inventory)
    liabilities = require_positive("current_liabilities", current_liabilities)
    return _compute(
        "quick_ratio",
        (assets - inv) / liabilities,
        {"current_assets": assets, "inventory": inv, "current_liabilities": liabilities},
        _F_QUICK_RATIO,
        _A_QUICK_RATIO,
    )


_F_CASH_RATIO = "Cash ratio = Cash and cash equivalents / Current liabilities"
_A_CASH_RATIO = ["Current liabilities must be positive; cash and cash equivalents must be non-negative."]


def cash_ratio(cash_and_equivalents, current_liabilities):
    cash = require_nonnegative("cash_and_equivalents", cash_and_equivalents)
    liabilities = require_positive("current_liabilities", current_liabilities)
    return _compute(
        "cash_ratio",
        cash / liabilities,
        {"cash_and_equivalents": cash, "current_liabilities": liabilities},
        _F_CASH_RATIO,
        _A_CASH_RATIO,
    )


# ---------------------------------------------------------------------------
# Leverage ratios
# ---------------------------------------------------------------------------

_F_DEBT_TO_EQUITY = "Debt-to-equity = Total debt / Shareholders' equity"
_A_DEBT_TO_EQUITY = ["Shareholders' equity must be positive; total debt must be non-negative."]


def debt_to_equity(total_debt, shareholders_equity):
    debt = require_nonnegative("total_debt", total_debt)
    equity = _require_positive_with_hint(
        "shareholders_equity",
        shareholders_equity,
        "Debt-to-equity requires positive shareholders_equity; it is not meaningful with zero or negative equity.",
    )
    return _compute(
        "debt_to_equity",
        debt / equity,
        {"total_debt": debt, "shareholders_equity": equity},
        _F_DEBT_TO_EQUITY,
        _A_DEBT_TO_EQUITY,
    )


_F_DEBT_TO_ASSETS = "Debt-to-assets = Total debt / Total assets"
_A_DEBT_TO_ASSETS = ["Total assets must be positive; total debt must be non-negative."]


def debt_to_assets(total_debt, total_assets):
    debt = require_nonnegative("total_debt", total_debt)
    assets = require_positive("total_assets", total_assets)
    return _compute(
        "debt_to_assets",
        debt / assets,
        {"total_debt": debt, "total_assets": assets},
        _F_DEBT_TO_ASSETS,
        _A_DEBT_TO_ASSETS,
    )


_F_EQUITY_MULTIPLIER = "Equity multiplier = Total assets / Shareholders' equity"
_A_EQUITY_MULTIPLIER = ["Shareholders' equity must be positive; total assets must be positive."]


def equity_multiplier(total_assets, shareholders_equity):
    assets = require_positive("total_assets", total_assets)
    equity = _require_positive_with_hint(
        "shareholders_equity",
        shareholders_equity,
        "Equity multiplier requires positive shareholders_equity.",
    )
    return _compute(
        "equity_multiplier",
        assets / equity,
        {"total_assets": assets, "shareholders_equity": equity},
        _F_EQUITY_MULTIPLIER,
        _A_EQUITY_MULTIPLIER,
    )


_F_INTEREST_COVERAGE = "Interest coverage = EBIT / Interest expense"
_A_INTEREST_COVERAGE = ["Interest expense must be positive; EBIT may be negative."]


def interest_coverage(ebit, interest_expense):
    earnings = as_number("ebit", ebit)
    interest = require_positive("interest_expense", interest_expense)
    return _compute(
        "interest_coverage",
        earnings / interest,
        {"ebit": earnings, "interest_expense": interest},
        _F_INTEREST_COVERAGE,
        _A_INTEREST_COVERAGE,
    )


# ---------------------------------------------------------------------------
# Market valuation ratios
# ---------------------------------------------------------------------------

_F_PE = "P/E = Price per share / Earnings per share"
_A_PE = ["Earnings per share must be positive; a negative P/E is not meaningful and is rejected."]


def pe_ratio(price_per_share, earnings_per_share):
    price = require_positive("price_per_share", price_per_share)
    eps = _require_positive_with_hint(
        "earnings_per_share",
        earnings_per_share,
        "P/E requires positive earnings_per_share; loss-making firms have no meaningful P/E.",
    )
    return _compute(
        "pe_ratio",
        price / eps,
        {"price_per_share": price, "earnings_per_share": eps},
        _F_PE,
        _A_PE,
    )


_F_PB = "P/B = Price per share / Book value per share"
_A_PB = ["Book value per share must be positive; price per share must be positive."]


def pb_ratio(price_per_share, book_value_per_share):
    price = require_positive("price_per_share", price_per_share)
    bvps = _require_positive_with_hint(
        "book_value_per_share",
        book_value_per_share,
        "P/B requires positive book_value_per_share; negative book equity makes P/B not meaningful.",
    )
    return _compute(
        "pb_ratio",
        price / bvps,
        {"price_per_share": price, "book_value_per_share": bvps},
        _F_PB,
        _A_PB,
    )


_F_PS = "P/S = Price per share / Sales per share"
_A_PS = ["Sales per share must be positive; price per share must be positive."]


def ps_ratio(price_per_share, sales_per_share):
    price = require_positive("price_per_share", price_per_share)
    sps = require_positive("sales_per_share", sales_per_share)
    return _compute(
        "ps_ratio",
        price / sps,
        {"price_per_share": price, "sales_per_share": sps},
        _F_PS,
        _A_PS,
    )


_F_DIVIDEND_YIELD = "Dividend yield = Dividend per share / Price per share"
_A_DIVIDEND_YIELD = ["Price per share must be positive; dividend per share must be non-negative."]


def dividend_yield(dividend_per_share, price_per_share):
    dps = require_nonnegative("dividend_per_share", dividend_per_share)
    price = require_positive("price_per_share", price_per_share)
    return _compute(
        "dividend_yield",
        dps / price,
        {"dividend_per_share": dps, "price_per_share": price},
        _F_DIVIDEND_YIELD,
        _A_DIVIDEND_YIELD,
    )


_F_EV_EBITDA = "EV/EBITDA = Enterprise value / EBITDA"
_A_EV_EBITDA = ["EBITDA must be positive; enterprise value may be negative only if net cash exceeds operating value, which is unusual."]


def ev_ebitda(enterprise_value, ebitda):
    ev = as_number("enterprise_value", enterprise_value)
    earnings = _require_positive_with_hint(
        "ebitda",
        ebitda,
        "EV/EBITDA requires positive ebitda; negative EBITDA makes the multiple not meaningful.",
    )
    return _compute(
        "ev_ebitda",
        ev / earnings,
        {"enterprise_value": ev, "ebitda": earnings},
        _F_EV_EBITDA,
        _A_EV_EBITDA,
    )


_F_PEG = "PEG = (P/E) / (earnings_growth_rate * 100), with earnings_growth_rate as a decimal"
_A_PEG = [
    "earnings_growth_rate is a decimal (15% -> 0.15); it is multiplied by 100 so PEG is P/E per percentage point of growth.",
    "Both P/E and the growth rate must be positive; PEG is not meaningful for negative earnings or negative growth.",
]


def peg_ratio(pe_ratio, earnings_growth_rate):
    pe = require_positive("pe_ratio", pe_ratio)
    growth = require_rate("earnings_growth_rate", earnings_growth_rate, greater_than=0.0)
    return _compute(
        "peg_ratio",
        pe / (growth * 100.0),
        {"pe_ratio": pe, "earnings_growth_rate": growth},
        _F_PEG,
        _A_PEG,
    )


# ---------------------------------------------------------------------------
# Batch interface
# ---------------------------------------------------------------------------

_RATIO_TABLE = {
    "gross_margin": (gross_margin, ("revenue", "cost_of_goods_sold")),
    "operating_margin": (operating_margin, ("revenue", "operating_income")),
    "net_margin": (net_margin, ("revenue", "net_income")),
    "roa": (roa, ("net_income", "total_assets")),
    "roe": (roe, ("net_income", "shareholders_equity")),
    "current_ratio": (current_ratio, ("current_assets", "current_liabilities")),
    "quick_ratio": (quick_ratio, ("current_assets", "inventory", "current_liabilities")),
    "cash_ratio": (cash_ratio, ("cash_and_equivalents", "current_liabilities")),
    "debt_to_equity": (debt_to_equity, ("total_debt", "shareholders_equity")),
    "debt_to_assets": (debt_to_assets, ("total_debt", "total_assets")),
    "equity_multiplier": (equity_multiplier, ("total_assets", "shareholders_equity")),
    "interest_coverage": (interest_coverage, ("ebit", "interest_expense")),
    "pe_ratio": (pe_ratio, ("price_per_share", "earnings_per_share")),
    "pb_ratio": (pb_ratio, ("price_per_share", "book_value_per_share")),
    "ps_ratio": (ps_ratio, ("price_per_share", "sales_per_share")),
    "dividend_yield": (dividend_yield, ("dividend_per_share", "price_per_share")),
    "ev_ebitda": (ev_ebitda, ("enterprise_value", "ebitda")),
    "peg_ratio": (peg_ratio, ("pe_ratio", "earnings_growth_rate")),
}

_ALL_RATIO_INPUTS = sorted({name for _, names in _RATIO_TABLE.values() for name in names})

_F_BATCH = "Compute each ratio from its definition using the supplied inputs; see individual ratio formulas."
_A_BATCH = [
    "Only ratios whose required inputs are present and valid are computed; the rest are listed under skipped with a reason.",
    "Missing inputs are never inferred, defaulted or invented; the only derived value is pe_ratio reused for peg_ratio when price_per_share and earnings_per_share were supplied.",
    "All ratios are decimal fractions (0.40 = 40%); inputs must be in one consistent currency.",
    "earnings_growth_rate inside inputs is a decimal; when rate_unit='percent' is requested it is the only nested key divided by 100 (declared in the registry as a rate key).",
]


def financial_ratios(inputs):
    """Compute every ratio that can be computed from the supplied inputs."""
    if not isinstance(inputs, dict):
        raise InputValidationError(
            f"Parameter 'inputs' must be an object mapping input names to numbers, got {type(inputs).__name__}."
        )
    unknown = sorted(set(inputs) - set(_ALL_RATIO_INPUTS))
    if unknown:
        raise InputValidationError(
            f"Unknown input name(s) for financial_ratios: {unknown}.",
            details={"unknown": unknown, "allowed": _ALL_RATIO_INPUTS},
        )
    computed = {}
    skipped = {}
    for name, (function, required) in _RATIO_TABLE.items():
        params = {}
        missing = []
        for key in required:
            if inputs.get(key) is not None:
                params[key] = inputs[key]
            elif key in computed:
                # Derived dependency: PEG can reuse a P/E computed from price and EPS.
                params[key] = computed[key]
            else:
                missing.append(key)
        if missing:
            skipped[name] = f"missing inputs: {', '.join(missing)}"
            continue
        try:
            envelope = function(**params)
        except CalculationError as exc:
            skipped[name] = exc.message
            continue
        computed[name] = envelope["result"]["value"]
    return make_result(
        "financial_ratios",
        {"inputs": dict(inputs)},
        {
            "computed": computed,
            "skipped": skipped,
            "computed_count": len(computed),
            "skipped_count": len(skipped),
        },
        {
            "computed": "ratio (decimal) per named ratio",
            "skipped": "reason per named ratio",
            "computed_count": "count",
            "skipped_count": "count",
        },
        _F_BATCH,
        _A_BATCH,
    )


# ---------------------------------------------------------------------------
# Registry specifications
# ---------------------------------------------------------------------------

def _money(description):
    return {"type": "number", "kind": "money", "required": True, "unit": "currency", "description": description}


def _per_share(description):
    return {"type": "number", "kind": "money", "required": True, "unit": "currency per share", "description": description}


def _ratio_spec(name, title, description, formula, assumptions, parameters):
    return {
        "name": name,
        "category": "financial_ratios",
        "title": title,
        "description": description,
        "formula": formula,
        "rate_convention": "Inputs are amounts in one currency; the output is a decimal ratio (0.40 = 40%).",
        "parameters": parameters,
        "outputs": {"value": {"unit": "ratio (decimal)", "description": description}},
        "assumptions": assumptions,
        "primary_output": "value",
    }


SPECS = {
    "gross_margin": _ratio_spec(
        "gross_margin", "Gross Margin", "Gross profit as a fraction of revenue.",
        _F_GROSS_MARGIN, _A_GROSS_MARGIN,
        {"revenue": _money("Revenue."), "cost_of_goods_sold": _money("Cost of goods sold.")},
    ),
    "operating_margin": _ratio_spec(
        "operating_margin", "Operating Margin", "Operating income as a fraction of revenue.",
        _F_OPERATING_MARGIN, _A_OPERATING_MARGIN,
        {"revenue": _money("Revenue."), "operating_income": _money("Operating income (EBIT).")},
    ),
    "net_margin": _ratio_spec(
        "net_margin", "Net Profit Margin", "Net income as a fraction of revenue.",
        _F_NET_MARGIN, _A_NET_MARGIN,
        {"revenue": _money("Revenue."), "net_income": _money("Net income.")},
    ),
    "roa": _ratio_spec(
        "roa", "Return on Assets", "Net income divided by total assets.",
        _F_ROA, _A_ROA,
        {"net_income": _money("Net income."), "total_assets": _money("Total assets.")},
    ),
    "roe": _ratio_spec(
        "roe", "Return on Equity", "Net income divided by shareholders' equity.",
        _F_ROE, _A_ROE,
        {"net_income": _money("Net income."), "shareholders_equity": _money("Shareholders' equity (must be > 0).")},
    ),
    "current_ratio": _ratio_spec(
        "current_ratio", "Current Ratio", "Current assets divided by current liabilities.",
        _F_CURRENT_RATIO, _A_CURRENT_RATIO,
        {"current_assets": _money("Current assets."), "current_liabilities": _money("Current liabilities (must be > 0).")},
    ),
    "quick_ratio": _ratio_spec(
        "quick_ratio", "Quick Ratio", "Current assets excluding inventory divided by current liabilities.",
        _F_QUICK_RATIO, _A_QUICK_RATIO,
        {"current_assets": _money("Current assets."), "inventory": _money("Inventory (non-negative)."), "current_liabilities": _money("Current liabilities (must be > 0).")},
    ),
    "cash_ratio": _ratio_spec(
        "cash_ratio", "Cash Ratio", "Cash and cash equivalents divided by current liabilities.",
        _F_CASH_RATIO, _A_CASH_RATIO,
        {"cash_and_equivalents": _money("Cash and cash equivalents."), "current_liabilities": _money("Current liabilities (must be > 0).")},
    ),
    "debt_to_equity": _ratio_spec(
        "debt_to_equity", "Debt-to-Equity", "Total debt divided by shareholders' equity.",
        _F_DEBT_TO_EQUITY, _A_DEBT_TO_EQUITY,
        {"total_debt": _money("Total debt."), "shareholders_equity": _money("Shareholders' equity (must be > 0).")},
    ),
    "debt_to_assets": _ratio_spec(
        "debt_to_assets", "Debt-to-Assets", "Total debt divided by total assets.",
        _F_DEBT_TO_ASSETS, _A_DEBT_TO_ASSETS,
        {"total_debt": _money("Total debt."), "total_assets": _money("Total assets (must be > 0).")},
    ),
    "equity_multiplier": _ratio_spec(
        "equity_multiplier", "Equity Multiplier", "Total assets divided by shareholders' equity.",
        _F_EQUITY_MULTIPLIER, _A_EQUITY_MULTIPLIER,
        {"total_assets": _money("Total assets."), "shareholders_equity": _money("Shareholders' equity (must be > 0).")},
    ),
    "interest_coverage": _ratio_spec(
        "interest_coverage", "Interest Coverage", "EBIT divided by interest expense.",
        _F_INTEREST_COVERAGE, _A_INTEREST_COVERAGE,
        {"ebit": _money("Earnings before interest and taxes."), "interest_expense": _money("Interest expense (must be > 0).")},
    ),
    "pe_ratio": _ratio_spec(
        "pe_ratio", "Price-to-Earnings Ratio", "Share price divided by earnings per share.",
        _F_PE, _A_PE,
        {"price_per_share": _per_share("Current share price."), "earnings_per_share": _per_share("Earnings per share (must be > 0).")},
    ),
    "pb_ratio": _ratio_spec(
        "pb_ratio", "Price-to-Book Ratio", "Share price divided by book value per share.",
        _F_PB, _A_PB,
        {"price_per_share": _per_share("Current share price."), "book_value_per_share": _per_share("Book value per share (must be > 0).")},
    ),
    "ps_ratio": _ratio_spec(
        "ps_ratio", "Price-to-Sales Ratio", "Share price divided by sales per share.",
        _F_PS, _A_PS,
        {"price_per_share": _per_share("Current share price."), "sales_per_share": _per_share("Sales per share (must be > 0).")},
    ),
    "dividend_yield": _ratio_spec(
        "dividend_yield", "Dividend Yield", "Dividend per share divided by share price.",
        _F_DIVIDEND_YIELD, _A_DIVIDEND_YIELD,
        {"dividend_per_share": _per_share("Annual dividend per share."), "price_per_share": _per_share("Current share price (must be > 0).")},
    ),
    "ev_ebitda": _ratio_spec(
        "ev_ebitda", "EV/EBITDA", "Enterprise value divided by EBITDA.",
        _F_EV_EBITDA, _A_EV_EBITDA,
        {"enterprise_value": _money("Enterprise value."), "ebitda": _money("EBITDA (must be > 0).")},
    ),
    "peg_ratio": _ratio_spec(
        "peg_ratio", "PEG Ratio", "P/E ratio divided by earnings growth in percentage points.",
        _F_PEG, _A_PEG,
        {
            "pe_ratio": {"type": "number", "kind": "number", "required": True, "unit": "multiple (x)", "description": "Price-to-earnings ratio (must be > 0)."},
            "earnings_growth_rate": {"type": "number", "kind": "rate", "required": True, "unit": "decimal (annual)", "description": "Expected earnings growth rate (must be > 0); PEG divides by growth * 100."},
        },
    ),
    "financial_ratios": {
        "name": "financial_ratios",
        "category": "financial_ratios",
        "title": "Batch Financial Ratios",
        "description": "Compute all ratios that can be computed from a dictionary of financial inputs; missing inputs are reported, never invented.",
        "formula": _F_BATCH,
        "rate_convention": "Amounts in one currency; ratios are decimal fractions. earnings_growth_rate is a decimal (15% -> 0.15).",
        "parameters": {
            "inputs": {
                "type": "object",
                "kind": "object",
                "rate_keys": ["earnings_growth_rate"],
                "required": True,
                "unit": "mapping of input name to number",
                "description": "Mapping containing any of the following keys: " + ", ".join(_ALL_RATIO_INPUTS) + ". Only earnings_growth_rate is treated as a rate for rate_unit='percent' conversion.",
                "allowed_keys": _ALL_RATIO_INPUTS,
            }
        },
        "outputs": {
            "computed": {"unit": "ratio (decimal) per named ratio", "description": "Ratios that were computed."},
            "skipped": {"unit": "reason per named ratio", "description": "Ratios not computed, with the reason."},
            "computed_count": {"unit": "count", "description": "Number of computed ratios."},
            "skipped_count": {"unit": "count", "description": "Number of skipped ratios."},
        },
        "assumptions": _A_BATCH,
        "primary_output": None,
    },
}
