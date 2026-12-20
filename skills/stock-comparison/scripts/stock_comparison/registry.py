"""Machine-readable capability catalog for the Stock Comparison Skill.

Downstream Skills (for example the future Financial Research Assistant) can
inspect supported inputs, modes, currencies, metric definitions, units and
neutral interpretation prompts without hard-coding them.
"""
from __future__ import annotations

import copy
from typing import Any

from .models import (
    DISPLAY_CURRENCY,
    DISPLAY_MULTIPLE,
    DISPLAY_NUMBER,
    DISPLAY_PERCENT,
    SCHEMA_VERSION,
    SKILL_NAME,
    SKILL_VERSION,
    STATUSES,
)
from .normalization.currency import SUPPORTED_CURRENCIES

FUNDAMENTAL_CATEGORIES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("profitability", ("revenue", "revenue_growth", "gross_margin", "operating_margin", "net_margin", "roa", "roe")),
    ("liquidity", ("current_ratio", "quick_ratio", "cash_ratio")),
    ("leverage", ("debt_to_equity", "debt_to_assets", "interest_coverage")),
    ("cash_flow", ("operating_cash_flow", "free_cash_flow", "cash_flow_growth", "cash_conversion")),
    ("efficiency", ("asset_turnover", "receivables_turnover", "inventory_turnover")),
)

FUNDAMENTAL_ORDER: tuple[str, ...] = tuple(
    metric for _category, metrics in FUNDAMENTAL_CATEGORIES for metric in metrics
)
VALUATION_ORDER: tuple[str, ...] = (
    "market_cap",
    "eps",
    "pe_ratio",
    "forward_pe",
    "earnings_yield",
    "pb_ratio",
    "ps_ratio",
    "enterprise_value",
    "ev_ebitda",
)
HISTORICAL_ORDER: tuple[str, ...] = ("cumulative_return", "annualized_return")
RISK_ORDER: tuple[str, ...] = ("annualized_volatility", "max_drawdown", "sharpe_ratio", "beta")

_GENERIC_PROMPT = (
    "Differences may reflect business model, accounting measurement, period alignment, currency or scale. "
    "This is a factual comparison, not an investment recommendation."
)


def _metric(
    name: str,
    label: str,
    *,
    group: str,
    category: str,
    display: str,
    unit: str,
    description: str,
    method: str,
    interpretation: str | None = None,
) -> dict[str, Any]:
    return {
        "name": name,
        "label": label,
        "group": group,
        "category": category,
        "display": display,
        "unit": unit,
        "description": description,
        "method": method,
        "interpretation_prompt": interpretation or _GENERIC_PROMPT,
    }


METRIC_CATALOG: dict[str, dict[str, Any]] = {
    # ------------------------------------------------------------------ fundamentals
    "revenue": _metric(
        "revenue", "Revenue", group="fundamental", category="profitability",
        display=DISPLAY_CURRENCY, unit="currency",
        description="Reported revenue for the aligned reporting period (normalized by the Financial Statement Analyzer).",
        method="Financial Statement Analyzer normalized statement field",
        interpretation="Scale differences may reflect business mix, consolidation scope, seasonality or currency; revenue size alone does not indicate quality.",
    ),
    "revenue_growth": _metric(
        "revenue_growth", "Revenue growth", group="fundamental", category="profitability",
        display=DISPLAY_PERCENT, unit="ratio",
        description="Year-over-year revenue growth as a decimal (0.10 = 10%); only computed against a positive prior-period base.",
        method="Financial Statement Analyzer year-over-year trend calculation",
        interpretation="Faster growth may reflect a smaller base, acquisitions, pricing or organic demand; durability and cash generation are not assessed here.",
    ),
    "gross_margin": _metric(
        "gross_margin", "Gross margin", group="fundamental", category="profitability",
        display=DISPLAY_PERCENT, unit="ratio",
        description="Gross profit as a fraction of revenue.",
        method="Financial Calculator gross_margin",
        interpretation="Margin differences may reflect product mix, pricing power, input costs, revenue recognition or classification differences across accounting standards.",
    ),
    "operating_margin": _metric(
        "operating_margin", "Operating margin", group="fundamental", category="profitability",
        display=DISPLAY_PERCENT, unit="ratio",
        description="Operating income as a fraction of revenue.",
        method="Financial Calculator operating_margin",
        interpretation="Operating profit subtotals are defined differently under US GAAP, IFRS/HKFRS and CAS, so differences may be partly definitional.",
    ),
    "net_margin": _metric(
        "net_margin", "Net profit margin", group="fundamental", category="profitability",
        display=DISPLAY_PERCENT, unit="ratio",
        description="Net income (consolidated, including non-controlling interests) as a fraction of revenue.",
        method="Financial Calculator net_margin",
        interpretation="Net margin reflects financing, tax and minority interests as well as operations; tax rates and one-off items are not normalized.",
    ),
    "roa": _metric(
        "roa", "Return on assets (ROA)", group="fundamental", category="profitability",
        display=DISPLAY_PERCENT, unit="ratio",
        description="Consolidated net income divided by average total assets.",
        method="Financial Calculator roa",
        interpretation="ROA depends on asset intensity and the average-balance convention; asset-heavy and asset-light models are not directly comparable.",
    ),
    "roe": _metric(
        "roe", "Return on equity (ROE)", group="fundamental", category="profitability",
        display=DISPLAY_PERCENT, unit="ratio",
        description="Profit attributable to owners over average parent equity (preferred) or consolidated net income over average total equity, as recorded in basis.",
        method="Financial Calculator roe",
        interpretation="ROE rises with leverage and can be distorted by negative or small equity; check the recorded basis and leverage before drawing conclusions.",
    ),
    "current_ratio": _metric(
        "current_ratio", "Current ratio", group="fundamental", category="liquidity",
        display=DISPLAY_MULTIPLE, unit="multiple",
        description="Current assets divided by current liabilities.",
        method="Financial Calculator current_ratio",
        interpretation="A higher current ratio may indicate liquidity or inefficient working capital; a lower ratio may reflect tighter working capital or liquidity risk.",
    ),
    "quick_ratio": _metric(
        "quick_ratio", "Quick ratio", group="fundamental", category="liquidity",
        display=DISPLAY_MULTIPLE, unit="multiple",
        description="(Current assets - Inventory) divided by current liabilities; skipped when inventory is unavailable.",
        method="Financial Calculator quick_ratio",
        interpretation="Inventory composition and receivables quality are not assessed; the ratio is not computed when inventory is unavailable.",
    ),
    "cash_ratio": _metric(
        "cash_ratio", "Cash ratio", group="fundamental", category="liquidity",
        display=DISPLAY_MULTIPLE, unit="multiple",
        description="Cash and cash equivalents divided by current liabilities; short-term investments are excluded.",
        method="Financial Calculator cash_ratio",
        interpretation="Very high cash ratios may reflect conservative financing or underused capital; available credit facilities are not included.",
    ),
    "debt_to_equity": _metric(
        "debt_to_equity", "Debt-to-equity", group="fundamental", category="leverage",
        display=DISPLAY_MULTIPLE, unit="multiple",
        description="Total interest-bearing debt divided by total equity (consolidated, including NCI); skipped when equity is non-positive.",
        method="Financial Calculator debt_to_equity",
        interpretation="Leverage capacity depends on cash flow stability, maturities and interest rates, none of which are captured by a single ratio.",
    ),
    "debt_to_assets": _metric(
        "debt_to_assets", "Debt-to-assets", group="fundamental", category="leverage",
        display=DISPLAY_MULTIPLE, unit="multiple",
        description="Total interest-bearing debt divided by total assets.",
        method="Financial Calculator debt_to_assets",
        interpretation="Lease liabilities are excluded from total debt by the Financial Statement Analyzer, which can understate obligations for lease-heavy businesses.",
    ),
    "interest_coverage": _metric(
        "interest_coverage", "Interest coverage", group="fundamental", category="leverage",
        display=DISPLAY_MULTIPLE, unit="multiple",
        description="Operating income (EBIT proxy) divided by interest expense (or finance costs proxy for IFRS/HKFRS).",
        method="Financial Calculator interest_coverage",
        interpretation="Coverage uses reported operating income and interest expense; capitalized interest, lease interest and bank charges may differ across standards.",
    ),
    "operating_cash_flow": _metric(
        "operating_cash_flow", "Operating cash flow", group="fundamental", category="cash_flow",
        display=DISPLAY_CURRENCY, unit="currency",
        description="Net cash from operating activities as reported.",
        method="Financial Statement Analyzer cash flow metric",
        interpretation="Cash flow timing and working-capital swings can make one year unrepresentative; multi-year patterns are not analyzed here.",
    ),
    "free_cash_flow": _metric(
        "free_cash_flow", "Free cash flow", group="fundamental", category="cash_flow",
        display=DISPLAY_CURRENCY, unit="currency",
        description="Operating cash flow minus capital expenditure (cash purchases of property, plant and equipment).",
        method="Financial Statement Analyzer cash flow metric",
        interpretation="Capex definitions and growth-stage investment needs differ by business model; free cash flow is not a measure of shareholder returns by itself.",
    ),
    "cash_flow_growth": _metric(
        "cash_flow_growth", "Operating cash flow growth", group="fundamental", category="cash_flow",
        display=DISPLAY_PERCENT, unit="ratio",
        description="Year-over-year growth in operating cash flow against a positive prior-period base.",
        method="Financial Statement Analyzer year-over-year trend calculation",
        interpretation="Cash flow growth can be volatile because of working-capital timing; a negative prior-period base makes percentage growth not meaningful.",
    ),
    "cash_conversion": _metric(
        "cash_conversion", "Cash conversion", group="fundamental", category="cash_flow",
        display=DISPLAY_PERCENT, unit="ratio",
        description="Operating cash flow divided by net income; skipped when net income is not positive.",
        method="Financial Statement Analyzer cash flow metric",
        interpretation="High conversion may reflect non-cash charges or working-capital inflows; low conversion may reflect growth investment or collection issues.",
    ),
    "asset_turnover": _metric(
        "asset_turnover", "Asset turnover", group="fundamental", category="efficiency",
        display=DISPLAY_MULTIPLE, unit="multiple",
        description="Revenue divided by average total assets.",
        method="Financial Statement Analyzer direct calculation",
        interpretation="Asset turnover is sensitive to asset ownership versus leasing and to average-balance conventions.",
    ),
    "receivables_turnover": _metric(
        "receivables_turnover", "Receivables turnover", group="fundamental", category="efficiency",
        display=DISPLAY_MULTIPLE, unit="multiple",
        description="Revenue divided by average accounts receivable.",
        method="Financial Statement Analyzer direct calculation",
        interpretation="Receivables turnover can reflect billing terms, channel mix or credit quality; it is skipped when comparable receivables are unavailable.",
    ),
    "inventory_turnover": _metric(
        "inventory_turnover", "Inventory turnover", group="fundamental", category="efficiency",
        display=DISPLAY_MULTIPLE, unit="multiple",
        description="Cost of revenue divided by average inventory.",
        method="Financial Statement Analyzer direct calculation",
        interpretation="Inventory turnover is not meaningful for service businesses without inventory and is skipped when inventory data is unavailable.",
    ),
    # ----------------------------------------------------------------------- valuation
    "market_cap": _metric(
        "market_cap", "Market capitalization", group="valuation", category="valuation",
        display=DISPLAY_CURRENCY, unit="currency",
        description="Share price multiplied by shares outstanding from the same market snapshot (trading currency).",
        method="Direct calculation from user-supplied market snapshot",
        interpretation="Market capitalization depends on the snapshot date, share class and share count convention; it is not an intrinsic value estimate.",
    ),
    "eps": _metric(
        "eps", "Earnings per share (basic)", group="valuation", category="valuation",
        display=DISPLAY_CURRENCY, unit="currency_per_share",
        description="Basic earnings per share from the aligned reporting period, in the financial reporting currency.",
        method="Financial Statement Analyzer normalized statement field",
        interpretation="Basic EPS uses weighted-average shares over the reporting period, whereas market capitalization uses snapshot shares outstanding; diluted EPS and adjustments are not substituted.",
    ),
    "pe_ratio": _metric(
        "pe_ratio", "P/E ratio (trailing)", group="valuation", category="valuation",
        display=DISPLAY_MULTIPLE, unit="multiple",
        description="Share price (converted to the reporting currency when needed) divided by basic EPS of the aligned annual reporting period. Interim or partial periods are skipped because TTM earnings are not constructed and interim EPS is not annualized.",
        method="Financial Calculator pe_ratio",
        interpretation="A higher P/E may reflect expected growth, earnings quality or market pricing; a lower P/E may reflect risk or cyclicality. Trailing here means the latest aligned annual reported period, not a constructed TTM figure; a single multiple is not a valuation verdict.",
    ),
    "forward_pe": _metric(
        "forward_pe", "Forward P/E", group="valuation", category="valuation",
        display=DISPLAY_MULTIPLE, unit="multiple",
        description="Share price divided by an explicitly user-supplied forward EPS forecast.",
        method="Financial Calculator pe_ratio with user-supplied forecast EPS",
        interpretation="Forward P/E depends entirely on the user-supplied forecast, which the Skill never generates or validates against consensus estimates.",
    ),
    "earnings_yield": _metric(
        "earnings_yield", "Earnings yield", group="valuation", category="valuation",
        display=DISPLAY_PERCENT, unit="ratio",
        description="Basic EPS of the aligned annual reporting period divided by share price (converted to the reporting currency when needed); skipped for non-annual periods.",
        method="Direct calculation (inverse of annual-basis trailing P/E)",
        interpretation="Earnings yield can be negative for loss-making companies; comparisons across tax regimes and accounting standards require care.",
    ),
    "pb_ratio": _metric(
        "pb_ratio", "P/B ratio", group="valuation", category="valuation",
        display=DISPLAY_MULTIPLE, unit="multiple",
        description="Share price divided by book value per share (book equity attributable to owners preferred, else total equity, divided by snapshot shares outstanding).",
        method="Financial Calculator pb_ratio",
        interpretation="Book value omits intangible value and depends on historical cost, impairments and accounting standards; P/B is not meaningful with non-positive book equity.",
    ),
    "ps_ratio": _metric(
        "ps_ratio", "P/S ratio", group="valuation", category="valuation",
        display=DISPLAY_MULTIPLE, unit="multiple",
        description="Share price divided by sales per share (annual reporting-period revenue divided by snapshot shares outstanding); skipped for non-annual periods.",
        method="Financial Calculator ps_ratio",
        interpretation="P/S ignores margins and leverage entirely and mixes reporting-period revenue with snapshot share counts, so it is only a scale-relative multiple.",
    ),
    "enterprise_value": _metric(
        "enterprise_value", "Enterprise value", group="valuation", category="valuation",
        display=DISPLAY_CURRENCY, unit="currency",
        description="Market capitalization (converted to the reporting currency when needed) plus total debt minus cash and cash equivalents.",
        method="Direct calculation from snapshot market capitalization and normalized balance sheet",
        interpretation="EV is skipped when total debt or cash is missing or incomplete; lease liabilities, short-term investments and non-controlling interests are not adjusted.",
    ),
    "ev_ebitda": _metric(
        "ev_ebitda", "EV/EBITDA", group="valuation", category="valuation",
        display=DISPLAY_MULTIPLE, unit="multiple",
        description="Enterprise value divided by EBITDA (reported operating income plus positive depreciation and amortization magnitude from the same aligned annual reporting period and reporting currency); skipped for non-annual periods.",
        method="Financial Calculator ev_ebitda",
        interpretation="EBITDA is a pre-interest, pre-tax, pre-depreciation proxy that ignores capital intensity and can differ across standards; it is skipped when D&A or positive EBITDA is unavailable.",
    ),
    # ------------------------------------------------------------- historical
    "cumulative_return": _metric(
        "cumulative_return", "Cumulative price return", group="historical", category="historical",
        display=DISPLAY_PERCENT, unit="ratio",
        description="Last price divided by first price minus one over the observation window (close prices by default; adjusted close only when explicitly requested).",
        method="Direct calculation from user-supplied price history",
        interpretation="Price returns exclude dividends unless an explicitly documented adjusted close series is used; the observation window affects the result.",
    ),
    "annualized_return": _metric(
        "annualized_return", "Annualized return", group="historical", category="historical",
        display=DISPLAY_PERCENT, unit="ratio",
        description="Geometric annualization of the cumulative return using elapsed calendar days (365.25 days per year).",
        method="Direct calculation from user-supplied price history",
        interpretation="Annualization smooths a multi-year path and can overstate or understate shorter windows; different windows are not directly comparable.",
    ),
    # ------------------------------------------------------------------ risk
    "annualized_volatility": _metric(
        "annualized_volatility", "Annualized volatility", group="risk", category="risk",
        display=DISPLAY_PERCENT, unit="ratio",
        description="Sample standard deviation of periodic simple returns multiplied by the square root of the annualization periods (default 252).",
        method="Direct calculation from user-supplied price history",
        interpretation="Volatility measures dispersion, not direction or tail risk; it assumes the chosen annualization periods suit the security's trading calendar.",
    ),
    "max_drawdown": _metric(
        "max_drawdown", "Maximum drawdown", group="risk", category="risk",
        display=DISPLAY_PERCENT, unit="ratio",
        description="Largest peak-to-trough decline in the price series, expressed as a positive fraction of the peak price.",
        method="Direct calculation from user-supplied price history",
        interpretation="Maximum drawdown is path-dependent and sample-specific; a small historical drawdown does not bound future losses.",
    ),
    "sharpe_ratio": _metric(
        "sharpe_ratio", "Sharpe ratio", group="risk", category="risk",
        display=DISPLAY_NUMBER, unit="number",
        description="(Annualized return - user-supplied annual risk-free rate) divided by annualized volatility.",
        method="Financial Calculator sharpe_ratio",
        interpretation="The Sharpe ratio penalizes upside and downside volatility equally and is undefined when volatility is zero or the risk-free rate is not supplied.",
    ),
    "beta": _metric(
        "beta", "Beta", group="risk", category="risk",
        display=DISPLAY_NUMBER, unit="number",
        description="Sample covariance of asset returns with benchmark returns divided by benchmark return variance, using common trading dates.",
        method="Financial Calculator beta",
        interpretation="Beta is a statistical estimate over the common observation window and depends on benchmark choice, local currency returns and thin trading; it is not a forecast.",
    ),
}

_METRIC_BY_NAME = METRIC_CATALOG


def list_metrics(group: str | None = None) -> list[dict[str, Any]]:
    """Return metric metadata, optionally filtered by group."""
    if group is not None and group not in ("fundamental", "valuation", "historical", "risk"):
        raise ValueError(f"Unsupported metric group: {group!r}")
    return [
        copy.deepcopy(spec) for spec in METRIC_CATALOG.values()
        if group is None or spec["group"] == group
    ]


def describe_metric(name: str) -> dict[str, Any]:
    """Return metadata for one metric name."""
    if name not in _METRIC_BY_NAME:
        raise KeyError(f"Unknown metric: {name!r}")
    return copy.deepcopy(_METRIC_BY_NAME[name])


def get_capabilities() -> dict[str, Any]:
    """Return a machine-readable capability summary for downstream Skills."""
    return {
        "name": SKILL_NAME,
        "version": SKILL_VERSION,
        "schema_version": SCHEMA_VERSION,
        "offline_only": True,
        "network_access": False,
        "automatic_data_retrieval": False,
        "input_formats": ["csv", "xlsx", "json", "pdf", "fsa_result", "python_objects"],
        "data_categories": [
            "financial_statements",
            "market_snapshots",
            "historical_prices",
            "fx_rates",
            "benchmarks",
            "licensing_metadata",
        ],
        "modes": ["auto", "fundamentals", "historical_performance"],
        "markets": ["US", "HK"],
        "currencies": list(SUPPORTED_CURRENCIES),
        "statuses": list(STATUSES),
        "metric_groups": {
            "fundamental": list(FUNDAMENTAL_ORDER),
            "valuation": list(VALUATION_ORDER),
            "historical": list(HISTORICAL_ORDER),
            "risk": list(RISK_ORDER),
        },
        "fundamental_categories": {name: list(metrics) for name, metrics in FUNDAMENTAL_CATEGORIES},
        "integrations": {
            "financial_statement_analyzer": "statements, normalization, ratios, trends, provenance, validation",
            "financial_calculator": [
                "gross_margin", "operating_margin", "net_margin", "roa", "roe",
                "current_ratio", "quick_ratio", "cash_ratio", "debt_to_equity",
                "debt_to_assets", "interest_coverage", "pe_ratio", "pb_ratio",
                "ps_ratio", "ev_ebitda", "sharpe_ratio", "beta",
            ],
        },
        "licensing_fields": [
            "source_name", "source_url", "license_name", "usage_scope",
            "redistribution_allowed", "commercial_use_allowed", "license_verified",
        ],
        "notes": [
            "All market data must be supplied locally by the user; no market data APIs or scraping are used.",
            "Currencies are never converted without an explicit user-provided FX record.",
            "Missing values are never replaced with zero or interpolated.",
        ],
    }
