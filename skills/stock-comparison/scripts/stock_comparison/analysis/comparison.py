"""Side-by-side metric comparisons and deterministic key-difference detection.

Comparisons report factual differences and explicit caveats. They never rank
companies as "better investments" and never turn a single ratio into a
recommendation. Materiality thresholds are deterministic screens used to keep
the Key Differences section focused; they are not conclusions.
"""
from __future__ import annotations

import math
from typing import Any

from ..models import (
    COMPUTED,
    DISPLAY_CURRENCY,
    DISPLAY_MULTIPLE,
    DISPLAY_NUMBER,
    DISPLAY_PERCENT,
    INCOMPLETE,
    INVALID_INPUT,
    NOT_COMPARABLE,
    SKIPPED,
    issue,
    make_entry,
)
from ..normalization.currency import convert_amount, normalize_currency
from ..registry import METRIC_CATALOG

_MATERIALITY_RULES = {
    DISPLAY_PERCENT: "absolute difference >= 5.00 percentage points or relative difference >= 25%",
    DISPLAY_MULTIPLE: "relative difference >= 20% or absolute difference >= 0.50x",
    DISPLAY_NUMBER: "relative difference >= 25% or absolute difference >= 0.30",
    DISPLAY_CURRENCY: "relative difference >= 15%",
}


def format_value(value: Any, display: str | None, currency: str | None = None, unit: str | None = None) -> str:
    """Format one metric value for Markdown reports or observation text."""
    if value is None:
        return "n/a"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if not math.isfinite(number):
        return "n/a"
    if display == DISPLAY_PERCENT:
        return f"{number * 100:.2f}%"
    if display == DISPLAY_MULTIPLE:
        return f"{number:.2f}x"
    if display == DISPLAY_CURRENCY:
        suffix = " per share" if unit == "currency_per_share" else ""
        return f"{currency or 'units'} {number:,.2f}{suffix}"
    return f"{number:.2f}"


def format_difference(value: Any, display: str | None, currency: str | None = None) -> str:
    """Format an absolute difference between two metric values."""
    if value is None:
        return "n/a"
    number = float(value)
    if display == DISPLAY_PERCENT:
        return f"{number * 100:+.2f} pp"
    if display == DISPLAY_MULTIPLE:
        return f"{number:+.2f}x"
    if display == DISPLAY_CURRENCY:
        sign = "+" if number >= 0 else "-"
        return f"{sign}{currency or 'units'} {abs(number):,.2f}"
    return f"{number:+.2f}"


def _synthetic_rollup(status: str, reason: str, display: str | None = None) -> dict[str, Any]:
    return make_entry(status, reason=reason, display=display)


def _currency_comparison(
    companies: list[str],
    values: dict[str, float | None],
    entries: dict[str, dict[str, Any]],
    computed: list[str],
    comparison_currency: str | None,
    fx_rates: list[dict[str, Any]] | None,
) -> tuple[dict[str, float | None], dict[str, dict[str, Any]], bool, str | None, str | None]:
    currencies = {t: entries[t].get("currency") for t in companies}
    converted: dict[str, float | None] = {}
    conversions: dict[str, dict[str, Any]] = {}
    computed_currencies = {currencies[t] for t in computed}
    if len(computed) <= 1:
        only = computed[0] if computed else None
        if only is not None and currencies[only] is None:
            return {}, {}, False, None, f"Currency is unavailable for {only}; amount differences cannot be computed."
        return dict(values), {}, True, (currencies[only] if only else None), None
    if any(currency is None for currency in computed_currencies):
        missing = [t for t in computed if currencies[t] is None]
        return {}, {}, False, None, f"Currency is unavailable for {', '.join(missing)}; amount differences cannot be computed."
    if len(computed_currencies) == 1:
        common = next(iter(computed_currencies))
        return dict(values), {}, True, common, None
    if comparison_currency is None:
        currency_text = ", ".join(
            f"{t}={currencies[t] or 'unknown'}" for t in companies
        )
        return (
            {}, {}, False, None,
            f"Currencies differ or are unavailable ({currency_text}); supply comparison_currency and "
            "user-provided fx_rates to compare amounts across currencies.",
        )
    target = normalize_currency(comparison_currency)
    failures: list[str] = []
    for ticker in companies:
        if values[ticker] is None:
            converted[ticker] = None
            continue
        amount = values[ticker]
        source_currency = currencies[ticker]
        if source_currency is None:
            failures.append(f"{ticker}: currency is unavailable")
            continue
        result = convert_amount(amount, source_currency, target, fx_rates)
        if result["status"] != COMPUTED:
            failures.append(f"{ticker}: {result['reason']}")
            continue
        converted[ticker] = result["value"]
        if result["conversion"] is not None:
            conversions[ticker] = result["conversion"]
    if failures:
        return {}, {}, False, target, "Currency conversion unavailable: " + "; ".join(failures)
    return converted, conversions, True, target, None


def build_comparison_row(
    metric: str,
    entries: dict[str, dict[str, Any]],
    *,
    companies: list[str],
    display: str | None = None,
    unit: str | None = None,
    currency_metric: bool = False,
    comparison_currency: str | None = None,
    fx_rates: list[dict[str, Any]] | None = None,
    accounting_standards: dict[str, str | None] | None = None,
    periods_by_company: dict[str, str | None] | None = None,
    periods_aligned: bool = True,
    period_reason: str | None = None,
    extra_caveats: list[str] | None = None,
    accounting_relevant: bool = True,
) -> dict[str, Any]:
    """Build one side-by-side comparison row with explicit status and caveats."""
    catalog = METRIC_CATALOG.get(metric, {})
    resolved_display = display or catalog.get("display")
    resolved_unit = unit or catalog.get("unit")
    label = catalog.get("label", metric)
    category = catalog.get("category")

    completed_entries: dict[str, dict[str, Any]] = {}
    for ticker in companies:
        entry = entries.get(ticker)
        if entry is None:
            entry = _synthetic_rollup(SKIPPED, "Metric entry is unavailable for this company.", resolved_display)
        completed_entries[ticker] = entry

    values: dict[str, float | None] = {
        ticker: (
            completed_entries[ticker]["value"]
            if completed_entries[ticker].get("status") == COMPUTED and completed_entries[ticker].get("value") is not None
            else None
        )
        for ticker in companies
    }
    computed = [ticker for ticker in companies if values[ticker] is not None]
    invalid = [ticker for ticker in companies if completed_entries[ticker].get("status") == INVALID_INPUT]
    curation_reasons: list[str] = []

    caveats: list[str] = []
    standards = accounting_standards or {}
    if accounting_relevant:
        known_standards = {
            ticker: str(standards[ticker]).upper()
            for ticker in companies
            if standards.get(ticker) not in (None, "", "unknown")
        }
        if len(set(known_standards.values())) > 1:
            detail = ", ".join(f"{t}={standards.get(t)}" for t in companies)
            caveats.append(
                f"Accounting standards differ ({detail}); measurement, presentation and classification "
                "differences may affect comparability."
            )
        unknown_standards = [ticker for ticker in companies if standards.get(ticker) in (None, "", "unknown")]
        if unknown_standards:
            caveats.append(
                f"Accounting standard is unknown for {', '.join(unknown_standards)}; comparability cannot be verified."
            )
        if len(set(known_standards.values())) <= 1 and not unknown_standards:
            accounting_comparable: bool | None = True
        elif len(set(known_standards.values())) > 1:
            accounting_comparable = False
        else:
            accounting_comparable = None
    else:
        accounting_comparable = None

    bases = {
        completed_entries[ticker].get("basis")
        for ticker in computed
        if completed_entries[ticker].get("basis")
    }
    basis_comparable = len(bases) <= 1
    if not basis_comparable:
        detail = ", ".join(
            f"{ticker}={completed_entries[ticker].get('basis')}" for ticker in computed
            if completed_entries[ticker].get("basis")
        )
        caveats.append(f"Accounting basis differs across companies ({detail}); differences are not computed.")

    comparison_values: dict[str, float | None] = {}
    conversions: dict[str, dict[str, Any]] = {}
    comparison_currency_resolved: str | None = None
    currency_comparable = True
    currency_reason: str | None = None
    if currency_metric:
        comparison_values, conversions, currency_comparable, comparison_currency_resolved, currency_reason = _currency_comparison(
            companies, values, completed_entries, computed, comparison_currency, fx_rates,
        )
        if not currency_comparable and currency_reason:
            caveats.append(currency_reason)
    else:
        comparison_values = {ticker: values[ticker] for ticker in companies}
        currencies = {completed_entries[ticker].get("currency") for ticker in computed}
        currencies.discard(None)
        comparison_currency_resolved = next(iter(currencies)) if len(currencies) == 1 else None

    if not periods_aligned:
        caveats.append(period_reason or "Reporting periods are not aligned across companies.")

    if extra_caveats:
        caveats.extend(item for item in extra_caveats if item)

    differences: dict[str, dict[str, Any]] = {}
    base: str | None = None
    comparable_now = periods_aligned and basis_comparable and (not currency_metric or currency_comparable)
    if comparable_now and len(computed) >= 2:
        base = computed[0]
        base_value = comparison_values.get(base)
        if base_value is None:
            base_value = values.get(base)
        for ticker in computed[1:]:
            value = comparison_values.get(ticker, values.get(ticker))
            if value is None or base_value is None:
                continue
            absolute = value - base_value
            relative: float | None
            relative_note = None
            if base_value != 0:
                relative = absolute / abs(base_value)
            else:
                relative = None
                relative_note = "Base value is zero; relative difference is undefined."
            differences[ticker] = {
                "base_company": base,
                "absolute": absolute,
                "relative": relative,
                "relative_note": relative_note,
                "values_used": "converted" if conversions else "original",
            }

    if not computed:
        if invalid:
            status = INVALID_INPUT
            reason = "Invalid input for: " + "; ".join(
                f"{ticker}: {completed_entries[ticker].get('reason')}" for ticker in invalid
            )
        elif any(completed_entries[t].get("status") == NOT_COMPARABLE for t in companies) or not periods_aligned:
            status = NOT_COMPARABLE
            reason = period_reason or "Metric is not comparable across the supplied companies."
            skipped_parts = [
                f"{t}: {completed_entries[t].get('reason')}" for t in companies
                if completed_entries[t].get("status") != NOT_COMPARABLE
            ]
            if skipped_parts and not periods_aligned and period_reason:
                reason = f"{period_reason} " + " | ".join(skipped_parts)
        elif any(completed_entries[t].get("status") == INCOMPLETE for t in companies):
            status = INCOMPLETE
            reason = "; ".join(
                f"{t}: {completed_entries[t].get('reason')}" for t in companies
                if completed_entries[t].get("status") == INCOMPLETE
            )
        else:
            status = SKIPPED
            reason = "; ".join(
                f"{t}: {completed_entries[t].get('reason')}" for t in companies
                if completed_entries[t].get("reason")
            ) or "Metric is unavailable for all companies."
    elif not periods_aligned:
        status = NOT_COMPARABLE
        reason = period_reason or "Reporting periods are not aligned across companies."
    elif not basis_comparable:
        status = NOT_COMPARABLE
        reason = "Accounting basis differs across companies; values are shown but differences are not computed."
    elif currency_metric and not currency_comparable:
        status = NOT_COMPARABLE
        reason = currency_reason or "Currencies are not comparable without explicit FX conversion."
    elif len(computed) == len(companies):
        status = COMPUTED
        reason = None
    else:
        status = INCOMPLETE
        missing_parts = [
            f"{ticker}: {completed_entries[ticker].get('reason')}"
            for ticker in companies if ticker not in computed
        ]
        reason = "Not computed for all companies -> " + "; ".join(missing_parts)

    company_status = {
        ticker: {
            "status": completed_entries[ticker].get("status"),
            "reason": completed_entries[ticker].get("reason"),
            "currency": completed_entries[ticker].get("currency"),
            "display": completed_entries[ticker].get("display", resolved_display),
            "method": completed_entries[ticker].get("method"),
            "calculator": completed_entries[ticker].get("calculator"),
            "formula": completed_entries[ticker].get("formula"),
            "periods_used": completed_entries[ticker].get("periods_used", []),
            "basis": completed_entries[ticker].get("basis"),
        }
        for ticker in companies
    }

    row = {
        "metric": metric,
        "label": label,
        "category": category,
        "display": resolved_display,
        "unit": resolved_unit,
        "status": status,
        "complete": status == COMPUTED,
        "reason": reason,
        "values": values,
        "comparison_values": comparison_values if currency_metric else {},
        "comparison_currency": comparison_currency_resolved,
        "currencies": {ticker: completed_entries[ticker].get("currency") for ticker in companies},
        "conversions": conversions,
        "differences": differences,
        "comparison": {
            "base_company": base,
            "comparable": bool(differences),
            "currency_comparable": currency_comparable,
            "accounting_comparable": accounting_comparable,
            "basis_comparable": basis_comparable,
            "periods_aligned": periods_aligned,
            "computed_companies": computed,
        },
        "periods": dict(periods_by_company or {}),
        "caveats": caveats,
        "company_status": company_status,
    }
    return row


def _is_material(display: str | None, difference: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
    absolute = difference.get("absolute")
    relative = difference.get("relative")
    abs_value = abs(float(absolute)) if absolute is not None else 0.0
    rel_value = abs(float(relative)) if relative is not None else 0.0
    if display == DISPLAY_PERCENT:
        material = abs_value >= 0.05 or (relative is not None and rel_value >= 0.25)
    elif display == DISPLAY_MULTIPLE:
        material = (relative is not None and rel_value >= 0.20) or abs_value >= 0.5
    elif display == DISPLAY_NUMBER:
        material = (relative is not None and rel_value >= 0.25) or abs_value >= 0.30
    else:
        material = relative is not None and rel_value >= 0.15
    return material, {
        "rule": _MATERIALITY_RULES.get(display or "", "relative difference threshold"),
        "absolute_difference": absolute,
        "relative_difference": relative,
    }


def detect_key_differences(rows: list[dict[str, Any]], *, limit: int = 12) -> list[dict[str, Any]]:
    """Return factual, material differences with neutral trade-off prompts."""
    candidates: list[tuple[tuple[float, float, int], dict[str, Any]]] = []
    for index, row in enumerate(rows):
        if row.get("status") not in (COMPUTED, INCOMPLETE) or not row.get("differences"):
            continue
        material_diffs: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
        for ticker, difference in row["differences"].items():
            material, metadata = _is_material(row.get("display"), difference)
            if material:
                material_diffs.append((ticker, difference, metadata))
        if not material_diffs:
            continue
        strongest_ticker, strongest_diff, strongest_meta = max(
            material_diffs,
            key=lambda item: (
                abs(item[1]["relative"]) if item[1].get("relative") is not None else 0.0,
                abs(item[1]["absolute"]) if item[1].get("absolute") is not None else 0.0,
            ),
        )
        display = row.get("display")
        unit = row.get("unit")
        converted = bool(row.get("conversions"))
        base = row["comparison"].get("base_company")
        values = row["comparison_values"] if converted and row.get("comparison_values") else row["values"]
        currency = row.get("comparison_currency") if converted else None
        if currency is None:
            currencies = {value for value in row.get("currencies", {}).values() if value}
            currency = next(iter(currencies)) if len(currencies) == 1 else None
        value_parts = [
            f"{ticker} = {format_value(values.get(ticker), display, currency, unit)}"
            for ticker in row["comparison"]["computed_companies"]
        ]
        observation = (
            f"{row['label']}: "
            + "; ".join(value_parts)
            + f". Difference vs {base}: {format_difference(strongest_diff['absolute'], display, currency)}"
        )
        if strongest_diff.get("relative") is not None:
            observation += f" ({strongest_diff['relative'] * 100:+.2f}% relative to {base})"
        observation += "."
        if converted:
            observation += f" Values converted to {row.get('comparison_currency')} using user-supplied FX rates."
        catalog = METRIC_CATALOG.get(row["metric"], {})
        interpretation = catalog.get(
            "interpretation_prompt",
            "Differences may reflect business model, accounting measurement, period alignment or scale.",
        )
        if "not an investment recommendation" not in interpretation.lower():
            interpretation = interpretation.rstrip() + " This is a factual comparison, not an investment recommendation."
        score = abs(strongest_diff.get("relative") or 0.0)
        candidates.append((
            (score, abs(strongest_diff.get("absolute") or 0.0), -index),
            {
                "metric": row["metric"],
                "label": row["label"],
                "category": row.get("category"),
                "display": display,
                "unit": unit,
                "base_company": base,
                "companies": row["comparison"]["computed_companies"],
                "values": {ticker: values.get(ticker) for ticker in row["comparison"]["computed_companies"]},
                "differences": row["differences"],
                "observation": observation,
                "interpretation": interpretation,
                "caveats": list(row.get("caveats", [])),
                "materiality": strongest_meta,
            },
        ))
    candidates.sort(key=lambda item: item[0], reverse=True)
    return [entry for _score, entry in candidates[:limit]]


def comparison_summary(rows: list[dict[str, Any]]) -> dict[str, int]:
    """Count comparison row statuses for the executive summary."""
    summary = {COMPUTED: 0, INCOMPLETE: 0, SKIPPED: 0, NOT_COMPARABLE: 0, INVALID_INPUT: 0}
    for row in rows:
        status = row.get("status")
        if status in summary:
            summary[status] += 1
    summary["total"] = len(rows)
    return summary


def collect_missing_metric_data(
    company_metrics: dict[str, dict[str, Any]],
    *,
    ticker_order: list[str],
    scope: str,
    period: str | None = None,
) -> list[dict[str, Any]]:
    """Collect skipped or incomplete metric entries into missing-data records."""
    records: list[dict[str, Any]] = []
    for ticker in ticker_order:
        metrics = (company_metrics.get(ticker) or {}).get("metrics") or {}
        for metric, entry in metrics.items():
            if entry.get("status") in (SKIPPED, INCOMPLETE, INVALID_INPUT):
                records.append({
                    "ticker": ticker,
                    "scope": scope,
                    "field": metric,
                    "period": period,
                    "reason": entry.get("reason"),
                    "status": entry.get("status"),
                })
    return records
