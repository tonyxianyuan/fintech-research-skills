"""Fundamental metric extraction and comparison for Stock Comparison.

Financial statement parsing, normalization, validation and ratio computation
are delegated to the Financial Statement Analyzer. This module only reads the
normalized results, maps them into the Stock Comparison metric vocabulary and
builds side-by-side comparison rows. No ratio formula is re-implemented.
"""
from __future__ import annotations

from typing import Any

from ..adapters.financial_adapter import field_sources, get_field, get_value
from ..models import (
    COMPUTED,
    DISPLAY_CURRENCY,
    DISPLAY_MULTIPLE,
    DISPLAY_PERCENT,
    INCOMPLETE,
    NOT_COMPARABLE,
    SKIPPED,
    make_entry,
)
from ..registry import FUNDAMENTAL_CATEGORIES, FUNDAMENTAL_ORDER
from .comparison import build_comparison_row

RATIO_PATHS: dict[str, tuple[str, str]] = {
    "gross_margin": ("profitability", "gross_margin"),
    "operating_margin": ("profitability", "operating_margin"),
    "net_margin": ("profitability", "net_margin"),
    "roa": ("profitability", "roa"),
    "roe": ("profitability", "roe"),
    "current_ratio": ("liquidity", "current_ratio"),
    "quick_ratio": ("liquidity", "quick_ratio"),
    "cash_ratio": ("liquidity", "cash_ratio"),
    "debt_to_equity": ("solvency", "debt_to_equity"),
    "debt_to_assets": ("solvency", "debt_to_assets"),
    "interest_coverage": ("solvency", "interest_coverage"),
    "asset_turnover": ("efficiency", "asset_turnover"),
    "receivables_turnover": ("efficiency", "receivables_turnover"),
    "inventory_turnover": ("efficiency", "inventory_turnover"),
    "operating_cash_flow": ("cash_flow", "operating_cash_flow"),
    "free_cash_flow": ("cash_flow", "free_cash_flow"),
    "cash_conversion": ("cash_flow", "cash_conversion"),
}

_DISPLAY_TO_UNIT = {
    DISPLAY_PERCENT: "ratio",
    DISPLAY_MULTIPLE: "multiple",
    "currency": "currency",
}

_FUNDAMENTAL_ORDER = list(FUNDAMENTAL_ORDER)
_CALCULATOR_METRICS = {name for name, (category, _key) in RATIO_PATHS.items() if category != "cash_flow"}


def _display_for_unit(unit: str | None) -> str | None:
    if unit == "ratio":
        return DISPLAY_PERCENT
    if unit == "multiple":
        return DISPLAY_MULTIPLE
    if unit == "currency":
        return "currency"
    return None


def _skipped_fundamental(metric: str, reason: str, *, calculator: str | None = None) -> dict[str, Any]:
    if metric in _CALCULATOR_METRICS:
        calculator = calculator or metric
    return make_entry(SKIPPED, reason=reason, calculator=calculator, formula=None, display=_FSA_DEFAULT_DISPLAY.get(metric))


_STATEMENT_FIELD_ORDER = ("income_statement", "balance_sheet", "cash_flow")
_DEBT_RATIO_METRICS = ("debt_to_equity", "debt_to_assets")


def _field_statement(analysis: dict[str, Any], field: str) -> str | None:
    for statement_type in _STATEMENT_FIELD_ORDER:
        if get_field(analysis, statement_type, field) is not None:
            return statement_type
    return None


def _provenance_sources(
    analysis: dict[str, Any] | None,
    fields: list[str] | tuple[str, ...],
    periods: list[str] | tuple[str, ...],
) -> list[dict[str, Any]]:
    """Collect field-level statement provenance for derived metric inputs."""
    if not analysis:
        return []
    sources: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for field in fields:
        statement_type = _field_statement(analysis, field)
        if statement_type is None:
            continue
        for period in periods:
            if get_value(analysis, statement_type, field, period) is None:
                continue
            for record in field_sources(analysis, statement_type, field, period):
                key = (
                    record.get("statement"), record.get("field"), record.get("period"),
                    record.get("page"), record.get("sheet"), record.get("raw_label"),
                    record.get("raw_value"), record.get("provenance"),
                )
                if key in seen:
                    continue
                seen.add(key)
                sources.append(dict(record))
    return sources


def _incomplete_total_debt(analysis: dict[str, Any], period_id: str) -> tuple[str | None, list[str]]:
    """Return a reason when total_debt was partially derived by the analyzer."""
    debt_field = get_field(analysis, "balance_sheet", "total_debt")
    if not debt_field or not debt_field.get("incomplete"):
        return None, []
    missing = [str(name) for name in (debt_field.get("missing_components") or [])]
    missing_text = ", ".join(missing) or "unspecified component(s)"
    reason = (
        f"Total debt for {period_id} is incomplete (derived from reported components only; "
        f"missing: {missing_text}); this ratio uses partial debt data and is not treated as fully verified."
    )
    return reason, missing


def copy_ratio_entry(
    metric: str,
    entry: dict[str, Any] | None,
    *,
    reporting_currency: str | None,
    period_id: str | None,
    analysis: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Convert a normalized Financial Statement Analyzer ratio into our entry."""
    if entry is None:
        return make_entry(
            SKIPPED,
            reason=f"Ratio '{metric}' is unavailable for period {period_id or 'unknown'} in the financial statement analysis.",
            calculator=metric,
            display=_FSA_DEFAULT_DISPLAY.get(metric),
        )
    display = entry.get("display")
    unit = _DISPLAY_TO_UNIT.get(display or "", None)
    calculator = entry.get("calculator") if metric in _CALCULATOR_METRICS else None
    input_fields = list(entry.get("input_fields") or [])
    if not input_fields and isinstance(entry.get("inputs"), dict):
        input_fields = list(entry["inputs"].keys())
    periods_used = list(entry.get("periods_used") or ([period_id] if period_id else []))
    sources = _provenance_sources(analysis, input_fields, periods_used)
    if entry.get("status") == COMPUTED and entry.get("value") is not None:
        return make_entry(
            COMPUTED,
            value=entry["value"],
            display=display,
            currency=reporting_currency if display == "currency" else None,
            formula=entry.get("formula"),
            inputs=dict(entry.get("inputs") or {}),
            input_fields=input_fields,
            periods_used=periods_used,
            basis=entry.get("basis"),
            calculator=entry.get("calculator"),
            method=entry.get("method") or ("calculator" if entry.get("calculator") else "direct"),
            convention=entry.get("convention"),
            sources=sources,
            assumptions=list(entry.get("calculator_assumptions") or []),
            extra={
                "unit": unit,
                "source": "financial_statement_analyzer.ratios",
                "fsa_status": entry.get("status"),
            },
        )
    return make_entry(
        SKIPPED,
        reason=entry.get("reason") or f"Ratio '{metric}' was skipped by the Financial Statement Analyzer.",
        display=display,
        formula=entry.get("formula"),
        inputs=dict(entry.get("inputs") or {}),
        input_fields=input_fields,
        periods_used=periods_used,
        basis=entry.get("basis"),
        calculator=entry.get("calculator") or (metric if metric in _CALCULATOR_METRICS else None),
        method=entry.get("method"),
        convention=entry.get("convention"),
        sources=sources,
        assumptions=list(entry.get("calculator_assumptions") or []),
        extra={"unit": unit, "source": "financial_statement_analyzer.ratios"},
    )


_FSA_DEFAULT_DISPLAY = {
    "revenue": DISPLAY_CURRENCY,
    "revenue_growth": DISPLAY_PERCENT,
    "gross_margin": DISPLAY_PERCENT,
    "operating_margin": DISPLAY_PERCENT,
    "net_margin": DISPLAY_PERCENT,
    "roa": DISPLAY_PERCENT,
    "roe": DISPLAY_PERCENT,
    "current_ratio": DISPLAY_MULTIPLE,
    "quick_ratio": DISPLAY_MULTIPLE,
    "cash_ratio": DISPLAY_MULTIPLE,
    "debt_to_equity": DISPLAY_MULTIPLE,
    "debt_to_assets": DISPLAY_MULTIPLE,
    "interest_coverage": DISPLAY_MULTIPLE,
    "operating_cash_flow": "currency",
    "free_cash_flow": "currency",
    "cash_flow_growth": DISPLAY_PERCENT,
    "cash_conversion": DISPLAY_PERCENT,
    "asset_turnover": DISPLAY_MULTIPLE,
    "receivables_turnover": DISPLAY_MULTIPLE,
    "inventory_turnover": DISPLAY_MULTIPLE,
}


def _statement_metric(
    analysis: dict[str, Any],
    metric: str,
    field: str,
    statement_type: str,
    period_id: str,
    reporting_currency: str | None,
    *,
    formula: str,
) -> dict[str, Any]:
    value = get_value(analysis, statement_type, field, period_id)
    field_entry = get_field(analysis, statement_type, field)
    sources = field_sources(analysis, statement_type, field, period_id)
    if value is None:
        return make_entry(
            SKIPPED,
            reason=f"Field '{field}' is unavailable for period {period_id}.",
            display=_FSA_DEFAULT_DISPLAY.get(metric),
            formula=formula,
            input_fields=[field],
            periods_used=[period_id],
            sources=sources,
            extra={
                "unit": "currency",
                "currency": reporting_currency,
                "source": "financial_statement_analyzer.statements",
                "field": field,
                "statement": statement_type,
                "field_status": (field_entry or {}).get("status"),
            },
        )
    return make_entry(
        COMPUTED,
        value=value,
        display=_FSA_DEFAULT_DISPLAY.get(metric),
        currency=reporting_currency,
        formula=formula,
        inputs={field: value},
        input_fields=[field],
        periods_used=[period_id],
        sources=sources,
        extra={
            "unit": "currency",
            "source": "financial_statement_analyzer.statements",
            "field": field,
            "statement": statement_type,
            "field_status": (field_entry or {}).get("status"),
        },
    )


def _trend_growth_metric(
    analysis: dict[str, Any],
    metric: str,
    growth_field: str,
    period_id: str,
    *,
    label: str,
) -> dict[str, Any]:
    formula = f"Growth = ({label}_current - {label}_prior) / {label}_prior"
    growth = ((analysis.get("trends") or {}).get("growth") or {})
    entries = growth.get(growth_field) or []
    trend = next((item for item in entries if item.get("period") == period_id), None)
    if trend is None:
        return make_entry(
            SKIPPED,
            reason=f"{label} growth is unavailable for {period_id} (no prior comparable reporting period).",
            display=DISPLAY_PERCENT,
            formula=formula,
            inputs={},
            input_fields=[growth_field],
            periods_used=[period_id],
            sources=_provenance_sources(analysis, [growth_field], [period_id]),
            extra={"unit": "ratio", "source": "financial_statement_analyzer.trends.growth"},
        )
    inputs = {
        "current_value": trend.get("current_value"),
        "prior_value": trend.get("prior_value"),
    }
    periods = [p for p in (trend.get("period"), trend.get("prior_period")) if p]
    sources = _provenance_sources(analysis, [growth_field], periods)
    extra = {
        "unit": "ratio",
        "prior_period": trend.get("prior_period"),
        "absolute_change": trend.get("absolute_change"),
        "source": "financial_statement_analyzer.trends.growth",
        "fsa_status": trend.get("status"),
    }
    if trend.get("status") == "computed" and trend.get("growth_rate") is not None:
        return make_entry(
            COMPUTED,
            value=trend["growth_rate"],
            display=DISPLAY_PERCENT,
            formula=formula,
            inputs=inputs,
            input_fields=[growth_field],
            periods_used=periods,
            sources=sources,
            extra=extra,
        )
    if trend.get("status") == "not_comparable":
        return make_entry(
            NOT_COMPARABLE,
            reason=trend.get("reason") or f"{label} growth is not comparable for {period_id}.",
            display=DISPLAY_PERCENT,
            formula=formula,
            inputs=inputs,
            input_fields=[growth_field],
            periods_used=periods,
            sources=sources,
            extra=extra,
        )
    return make_entry(
        SKIPPED,
        reason=trend.get("reason") or f"{label} growth is not meaningful or unavailable for {period_id}.",
        display=DISPLAY_PERCENT,
        formula=formula,
        inputs=inputs,
        input_fields=[growth_field],
        periods_used=periods,
        sources=sources,
        extra=extra,
    )


def extract_fundamentals(
    analysis: dict[str, Any] | None,
    period_id: str | None,
    *,
    ticker: str | None = None,
) -> dict[str, Any]:
    """Return {metric: entry} for every fundamental metric in the catalog."""
    if analysis is None:
        reason = "No financial statement data was supplied for this company."
        return {
            metric: _skipped_fundamental(metric, reason, calculator=metric if metric in _CALCULATOR_METRICS else None)
            for metric in _FUNDAMENTAL_ORDER
        }
    if not period_id:
        reason = "No reporting period could be selected for this company."
        return {
            metric: _skipped_fundamental(metric, reason, calculator=metric if metric in _CALCULATOR_METRICS else None)
            for metric in _FUNDAMENTAL_ORDER
        }
    company = analysis.get("company") or {}
    reporting_currency = company.get("reporting_currency")
    period_ratios = (analysis.get("ratios") or {}).get(period_id) or {}
    metrics: dict[str, Any] = {}

    # Revenue from the normalized income statement
    metrics["revenue"] = _statement_metric(
        analysis, "revenue", "revenue", "income_statement", period_id, reporting_currency,
        formula="Reported revenue (normalized by the Financial Statement Analyzer)",
    )

    # Ratios computed by the Financial Statement Analyzer / Calculator
    for metric, (category, key) in RATIO_PATHS.items():
        entry = (period_ratios.get(category) or {}).get(key)
        copied = copy_ratio_entry(
            metric, entry, reporting_currency=reporting_currency, period_id=period_id,
            analysis=analysis,
        )
        if metric in _DEBT_RATIO_METRICS and copied.get("status") == COMPUTED:
            debt_reason, missing_components = _incomplete_total_debt(analysis, period_id)
            if debt_reason:
                copied = make_entry(
                    INCOMPLETE,
                    reason=debt_reason,
                    display=copied.get("display"),
                    formula=copied.get("formula"),
                    inputs=copied.get("inputs"),
                    input_fields=copied.get("input_fields"),
                    periods_used=copied.get("periods_used"),
                    basis=copied.get("basis"),
                    calculator=copied.get("calculator"),
                    method=copied.get("method"),
                    convention=copied.get("convention"),
                    sources=copied.get("sources"),
                    assumptions=copied.get("assumptions"),
                    extra={
                        "unit": copied.get("unit"),
                        "source": copied.get("source"),
                        "fsa_status": copied.get("fsa_status"),
                        "provisional_value": copied.get("value"),
                        "provisional_calculator": copied.get("calculator"),
                        "incomplete_input": "total_debt",
                        "missing_components": missing_components,
                    },
                )
        metrics[metric] = copied

    # Growth metrics from normalized trends
    metrics["revenue_growth"] = _trend_growth_metric(
        analysis, "revenue_growth", "revenue", period_id, label="Revenue",
    )
    metrics["cash_flow_growth"] = _trend_growth_metric(
        analysis, "cash_flow_growth", "operating_cash_flow", period_id, label="Operating cash flow",
    )
    return {metric: metrics[metric] for metric in _FUNDAMENTAL_ORDER}


def compare_fundamentals(
    metrics_by_company: dict[str, dict[str, Any]],
    *,
    companies: list[str],
    accounting_standards: dict[str, str | None],
    periods_by_company: dict[str, str | None],
    periods_aligned: bool,
    period_reason: str | None,
    comparison_currency: str | None,
    fx_rates: list[dict[str, Any]] | None,
    fiscal_year_end_note: str | None = None,
) -> dict[str, dict[str, dict[str, Any]]]:
    """Build comparison rows grouped by fundamental category."""
    currency_metrics = {"revenue", "operating_cash_flow", "free_cash_flow"}
    grouped: dict[str, dict[str, dict[str, Any]]] = {}
    for category, metric_names in FUNDAMENTAL_CATEGORIES:
        rows: dict[str, dict[str, Any]] = {}
        for metric in metric_names:
            entries = {ticker: metrics_by_company.get(ticker, {}).get(metric) for ticker in companies}
            rows[metric] = build_comparison_row(
                metric,
                {ticker: entry for ticker, entry in entries.items() if entry is not None},
                companies=companies,
                currency_metric=metric in currency_metrics,
                comparison_currency=comparison_currency,
                fx_rates=fx_rates,
                accounting_standards=accounting_standards,
                periods_by_company=periods_by_company,
                periods_aligned=periods_aligned,
                period_reason=period_reason,
                extra_caveats=[fiscal_year_end_note] if fiscal_year_end_note else None,
            )
        grouped[category] = rows
    return grouped
