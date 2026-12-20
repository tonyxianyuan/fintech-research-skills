"""JSON and Markdown report builders for Stock Comparison results.

Sections are rendered only when supported by available data. Reported values,
deterministic calculations and analytical interpretation prompts are labelled
separately; the report never contains investment advice.
"""
from __future__ import annotations

import json
from typing import Any

from ..models import COMPUTED, INCOMPLETE, SKIPPED, INVALID_INPUT, NOT_COMPARABLE
from ..registry import (
    FUNDAMENTAL_CATEGORIES,
    HISTORICAL_ORDER,
    RISK_ORDER,
    VALUATION_ORDER,
)
from .comparison import format_difference, format_value

_SECTION_TITLES = (
    "Executive Summary",
    "Company Overview",
    "Financial Performance Comparison",
    "Profitability Comparison",
    "Liquidity and Leverage Comparison",
    "Cash Flow Comparison",
    "Valuation Comparison",
    "Historical Stock Performance",
    "Risk Comparison",
    "Key Differences",
    "Data Quality and Limitations",
    "Sources and Methodology",
)


def build_json(result: dict[str, Any], *, indent: int = 2) -> str:
    """Serialize a comparison result to strict JSON (no NaN or Infinity)."""
    return json.dumps(result, ensure_ascii=False, indent=indent, allow_nan=False)


def _escape(text: Any) -> str:
    return str(text if text is not None else "").replace("|", "\\|").replace("\n", " ").strip()


def _status_text(entry: dict[str, Any] | None) -> str:
    if not entry:
        return "unavailable"
    return str(entry.get("status", "unknown")).replace("_", " ")


def _cell(value: Any, row: dict[str, Any], currency: str | None = None) -> str:
    if value is None:
        return "n/a"
    return format_value(value, row.get("display"), currency, row.get("unit"))


def _row_currency(row: dict[str, Any]) -> str | None:
    if row.get("comparison_currency"):
        return row.get("comparison_currency")
    currencies = {value for value in (row.get("currencies") or {}).values() if value}
    return next(iter(currencies)) if len(currencies) == 1 else None


def _difference_cell(row: dict[str, Any]) -> str:
    differences = row.get("differences") or {}
    if not differences:
        return "-"
    currency = _row_currency(row)
    parts = [
        f"{ticker}: {format_difference(diff.get('absolute'), row.get('display'), currency)}"
        for ticker, diff in differences.items()
    ]
    return "; ".join(parts)


def _metric_table(rows: list[dict[str, Any]], companies: list[str]) -> list[str]:
    header = "| Metric | " + " | ".join(_escape(ticker) for ticker in companies) + " | Difference vs base |"
    separator = "|---|" + "|".join("---" for _ in companies) + "|---|"
    lines = [header, separator]
    notes: list[str] = []
    for row in rows:
        cells = [_escape(row.get("label") or row.get("metric"))]
        for ticker in companies:
            value = (row.get("values") or {}).get(ticker)
            cells.append(_cell(value, row, (row.get("currencies") or {}).get(ticker)))
        cells.append(_escape(_difference_cell(row)))
        lines.append("| " + " | ".join(cells) + " |")
        if row.get("status") != COMPUTED:
            status = _status_text({"status": row.get("status")})
            reason = _escape(row.get("reason") or "No reason recorded.")
            notes.append(f"- **{_escape(row.get('label') or row.get('metric'))}** ({status}): {reason}")
        for caveat in row.get("caveats") or []:
            note = f"- **{_escape(row.get('label') or row.get('metric'))}** caveat: {_escape(caveat)}"
            if note not in notes:
                notes.append(note)
    if notes:
        lines.append("")
        lines.append("Notes:")
        lines.extend(notes)
    return lines


def _has_values(rows: list[dict[str, Any]]) -> bool:
    return any(
        row.get("status") in (COMPUTED, INCOMPLETE)
        and any(value is not None for value in (row.get("values") or {}).values())
        for row in rows
    )


def _section_heading(index: int, title: str) -> list[str]:
    return ["", f"## {index}. {title}", ""]


def _executive_summary(result: dict[str, Any]) -> list[str]:
    scope = result.get("analysis_scope") or {}
    companies = result.get("companies") or []
    lines = ["## 1. Executive Summary", ""]
    lines.append(f"- **Comparison mode**: `{result.get('mode')}`.")
    scopes = []
    if scope.get("fundamentals"):
        scopes.append("financial fundamentals and valuation")
    if scope.get("historical_performance"):
        scopes.append("historical price performance and risk")
    lines.append(f"- **Analyses run**: {', '.join(scopes) if scopes else 'none'}.")
    lines.append(
        "- **Companies**: "
        + ", ".join(
            f"{_escape(item.get('ticker'))} ({_escape(item.get('name') or 'name unavailable')})"
            for item in companies
        )
        + "."
    )
    periods = result.get("reporting_periods") or {}
    if scope.get("fundamentals"):
        if periods.get("status") == "aligned":
            lines.append(f"- **Reporting period**: aligned at `{periods.get('period')}`.")
        elif periods.get("status") == "not_applicable":
            pass
        else:
            lines.append(
                f"- **Reporting period**: not aligned ({_escape(periods.get('reason') or 'no common period')})."
            )
        snapshot_ok = [item.get("ticker") for item in companies if (item.get("data_available") or {}).get("market_snapshot")]
        lines.append(
            "- **Market snapshots**: "
            + (", ".join(_escape(t) for t in snapshot_ok) if snapshot_ok else "none supplied or valid")
            + "."
        )
    summary = (result.get("comparison_results") or {}).get("summary") or {}
    for key, label in (
        ("fundamentals", "fundamental metrics"),
        ("valuation", "valuation metrics"),
        ("historical_performance", "historical return metrics"),
        ("risk", "risk metrics"),
    ):
        counts = summary.get(key)
        if counts:
            lines.append(
                f"- **{label.capitalize()}**: {counts.get('computed', 0)} computed, "
                f"{counts.get('incomplete', 0)} incomplete, {counts.get('skipped', 0)} skipped, "
                f"{counts.get('not_comparable', 0)} not comparable, "
                f"{counts.get('invalid_input', 0)} invalid (total {counts.get('total', 0)})."
            )
    key_differences = (result.get("comparison_results") or {}).get("key_differences") or []
    lines.append(f"- **Material differences identified**: {len(key_differences)}.")
    validation_summary = (result.get("validation") or {}).get("summary") or {}
    lines.append(
        f"- **Data-quality issues**: {validation_summary.get('error', 0)} error(s), "
        f"{validation_summary.get('warning', 0)} warning(s)."
    )
    lines.append(
        "- **Important**: Reported figures are user-supplied inputs, ratios and statistics are deterministic "
        "calculations, and interpretation prompts are analytical framing only. This report is not investment advice."
    )
    return lines


def _company_overview(result: dict[str, Any]) -> list[str]:
    companies = result.get("companies") or []
    tickers = [item.get("ticker") for item in companies]
    sources = result.get("data_sources") or {}
    lines = _section_heading(2, "Company Overview")
    lines.append(
        "| Ticker | Company | Market | Share class | Accounting standard | Reporting currency | Periods | "
        "Financials | Snapshot | Price history | Benchmark |"
    )
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|")
    for item in companies:
        available = item.get("data_available") or {}
        periods = item.get("periods") or []
        lines.append(
            "| "
            + " | ".join(
                _escape(value) for value in (
                    item.get("ticker"),
                    item.get("name") or "unknown",
                    item.get("market"),
                    item.get("share_class") or "unspecified",
                    item.get("accounting_standard") or "unknown",
                    item.get("reporting_currency") or "unknown",
                    ", ".join(str(p) for p in periods) if periods else "none",
                    "yes" if available.get("financial_statements") else "no",
                    "yes" if available.get("market_snapshot") else "no",
                    "yes" if available.get("price_history") else "no",
                    "yes" if available.get("benchmark") else "no",
                )
            )
            + " |"
        )
    lines.append("")
    valuation_metrics = result.get("valuation_metrics") or {}
    snapshot_rows = [
        (ticker, valuation_metrics[ticker]) for ticker in tickers
        if valuation_metrics.get(ticker) and valuation_metrics[ticker].get("price") is not None
    ]
    if snapshot_rows:
        lines.append("### Market snapshot details")
        lines.append("")
        lines.append("| Ticker | Observation date | Price | Currency | Shares outstanding | Share class | Source | Data timestamp |")
        lines.append("|---|---|---|---|---|---|---|---|")
        for ticker, bundle in snapshot_rows:
            shares = bundle.get("shares_outstanding")
            lines.append(
                "| "
                + " | ".join(
                    _escape(value) for value in (
                        ticker,
                        bundle.get("observation_date"),
                        f"{bundle.get('price'):,.2f}" if isinstance(bundle.get("price"), (int, float)) else bundle.get("price"),
                        bundle.get("currency"),
                        f"{shares:,.0f}" if isinstance(shares, (int, float)) else "unknown",
                        bundle.get("share_class") or "unspecified",
                        bundle.get("source"),
                        bundle.get("data_timestamp") or "unknown",
                    )
                )
                + " |"
            )
        lines.append("")
    financial_sources = sources.get("financial_statements") or {}
    source_lines = []
    for ticker in tickers:
        meta = financial_sources.get(ticker) or {}
        if meta.get("status") == "unavailable":
            source_lines.append(f"- **{_escape(ticker)}** financial statements: unavailable ({_escape(meta.get('reason'))}).")
        elif meta.get("type"):
            source_lines.append(
                f"- **{_escape(ticker)}** financial statements: {_escape(meta.get('type'))}"
                + (f", file `{_escape(meta.get('file_name'))}`" if meta.get("file_name") else "")
                + (f", format {_escape(meta.get('file_format'))}" if meta.get("file_format") else "")
                + (f", SHA-256 `{_escape(meta.get('sha256'))}`" if meta.get("sha256") else "")
                + "."
            )
    if source_lines:
        lines.append("### Financial statement inputs")
        lines.append("")
        lines.extend(source_lines)
    return lines


def _fundamental_section(
    result: dict[str, Any],
    index: int,
    title: str,
    rows: list[dict[str, Any]],
    tickers: list[str],
) -> list[str]:
    if not _has_values(rows):
        return []
    lines = _section_heading(index, title)
    periods = result.get("reporting_periods") or {}
    if periods.get("status") == "aligned":
        lines.append(f"Reporting period: `{periods.get('period')}`.")
    else:
        selected = periods.get("selected_period_by_company") or {}
        detail = ", ".join(f"{ticker}={selected.get(ticker) or 'n/a'}" for ticker in tickers)
        lines.append(
            f"Reporting period: not aligned across companies ({detail}). Values are shown for each company's own "
            "period and differences are not computed."
        )
    lines.append("")
    lines.extend(_metric_table(rows, tickers))
    return lines


def _valuation_section(result: dict[str, Any], tickers: list[str]) -> list[str]:
    rows_map = result.get("valuation_comparisons") or {}
    rows = [rows_map[metric] for metric in VALUATION_ORDER if metric in rows_map]
    if not _has_values(rows):
        return []
    lines = _section_heading(7, "Valuation Comparison")
    lines.append(
        "Valuation metrics combine user-supplied market snapshots with normalized financial statements. "
        "Market amounts are converted only with explicit user-supplied FX records; skipped or incomplete "
        "metrics are listed with reasons."
    )
    lines.append("")
    lines.extend(_metric_table(rows, tickers))
    conversions: list[dict[str, Any]] = []
    seen_conversions: set[tuple[Any, ...]] = set()
    for ticker in tickers:
        bundle = (result.get("valuation_metrics") or {}).get(ticker) or {}
        for conversion in bundle.get("conversions") or []:
            key = (conversion.get("ticker") or ticker, conversion.get("source_currency"), conversion.get("target_currency"), conversion.get("rate"), conversion.get("rate_date"))
            if key not in seen_conversions:
                seen_conversions.add(key)
                conversions.append({"ticker": conversion.get("ticker") or ticker, **conversion})
    for metric, row in rows_map.items():
        for ticker, conversion in (row.get("conversions") or {}).items():
            key = (ticker, conversion.get("source_currency"), conversion.get("target_currency"), conversion.get("rate"), conversion.get("rate_date"))
            if key not in seen_conversions:
                seen_conversions.add(key)
                conversions.append({"ticker": ticker, "metric": metric, **conversion})
    if conversions:
        lines.append("")
        lines.append("FX conversions used for valuation:")
        for conversion in conversions:
            lines.append(
                f"- {_escape(conversion.get('ticker'))}: 1 {_escape(conversion.get('source_currency'))} = "
                f"{conversion.get('rate')} {_escape(conversion.get('target_currency'))} "
                f"(rate date {_escape(conversion.get('rate_date'))}, source: {_escape(conversion.get('rate_source'))}, "
                f"direction: {_escape(conversion.get('direction_label') or conversion.get('direction'))})."
            )
    return lines


def _historical_section(result: dict[str, Any], tickers: list[str]) -> list[str]:
    historical = result.get("historical_performance_metrics") or {}
    comparisons = (result.get("historical_comparisons") or {}).get("metrics") or {}
    rows = [comparisons[metric] for metric in HISTORICAL_ORDER if metric in comparisons]
    computed_tickers = [
        ticker for ticker in tickers if (historical.get(ticker) or {}).get("status") == COMPUTED
    ]
    if not computed_tickers:
        return []
    lines = _section_heading(8, "Historical Stock Performance")
    lines.append("| Ticker | Price basis | Currency | Start date | End date | Observations | Calendar days |")
    lines.append("|---|---|---|---|---|---|---|")
    for ticker in tickers:
        bundle = historical.get(ticker) or {}
        window = bundle.get("window") or {}
        lines.append(
            "| "
            + " | ".join(
                _escape(value) for value in (
                    ticker,
                    bundle.get("price_basis") or "n/a",
                    bundle.get("currency") or "unknown",
                    window.get("start_date") or "n/a",
                    window.get("end_date") or "n/a",
                    window.get("observations") if window else "n/a",
                    window.get("calendar_days") if window else "n/a",
                )
            )
            + " |"
        )
    lines.append("")
    lines.extend(_metric_table(rows, tickers))
    relative = (result.get("historical_comparisons") or {}).get("relative_performance") or []
    if relative:
        lines.append("")
        lines.append("### Relative performance over common dates")
        lines.append("")
        lines.append("| Base | Company | Status | Common window | Common observations | Base cumulative return | Company cumulative return | Relative difference |")
        lines.append("|---|---|---|---|---|---|---|---|")
        for item in relative:
            relative_value = item.get("relative_difference")
            lines.append(
                "| "
                + " | ".join(
                    _escape(value) for value in (
                        item.get("base_company"),
                        item.get("company"),
                        _status_text(item),
                        f"{item.get('common_start') or 'n/a'} to {item.get('common_end') or 'n/a'}",
                        item.get("common_observations") if item.get("common_observations") is not None else "n/a",
                        format_value(item.get("base_cumulative_return"), "percent") if item.get("base_cumulative_return") is not None else "n/a",
                        format_value(item.get("company_cumulative_return"), "percent") if item.get("company_cumulative_return") is not None else "n/a",
                        format_difference(relative_value, "percent") if relative_value is not None else "n/a",
                    )
                )
                + " |"
            )
        notes = []
        for item in relative:
            if item.get("status") != COMPUTED:
                notes.append(f"- **{_escape(item.get('base_company'))} vs {_escape(item.get('company'))}**: {_escape(item.get('reason'))}")
            for caveat in item.get("caveats") or []:
                notes.append(f"- {_escape(caveat)}")
        if notes:
            lines.append("")
            lines.append("Notes:")
            lines.extend(dict.fromkeys(notes))
    return lines


def _risk_section(result: dict[str, Any], tickers: list[str]) -> list[str]:
    risk_metrics = result.get("risk_metrics") or {}
    comparisons = (result.get("risk_comparisons") or {}).get("metrics") or {}
    rows = [comparisons[metric] for metric in RISK_ORDER if metric in comparisons]
    correlations = (result.get("risk_comparisons") or {}).get("correlations") or []
    has_risk = any(
        (risk_metrics.get(ticker) or {}).get(metric, {}).get("status") == COMPUTED
        for ticker in tickers for metric in RISK_ORDER
    )
    if not has_risk and not any(item.get("status") == COMPUTED for item in correlations):
        return []
    lines = _section_heading(9, "Risk Comparison")
    if _has_values(rows):
        lines.extend(_metric_table(rows, tickers))
    else:
        lines.append("No risk metrics could be computed from the supplied price history.")
    if correlations:
        lines.append("")
        lines.append("### Pairwise return correlation")
        lines.append("")
        lines.append("| Pair | Status | Correlation | Common price dates | Return observations | Window |")
        lines.append("|---|---|---|---|---|---|")
        for item in correlations:
            pair = item.get("pair") or ["", ""]
            observations = item.get("observations") or {}
            window = item.get("window") or {}
            lines.append(
                "| "
                + " | ".join(
                    _escape(value) for value in (
                        f"{pair[0]} vs {pair[1]}",
                        _status_text(item),
                        f"{item.get('value'):.4f}" if isinstance(item.get("value"), (int, float)) else "n/a",
                        observations.get("price_observations", "n/a"),
                        observations.get("return_observations", "n/a"),
                        f"{window.get('start_date') or 'n/a'} to {window.get('end_date') or 'n/a'}",
                    )
                )
                + " |"
            )
        notes = [
            f"- **{item.get('pair', ['', ''])[0]} vs {item.get('pair', ['', ''])[1]}**: {_escape(item.get('reason'))}"
            for item in correlations if item.get("status") != COMPUTED
        ]
        if notes:
            lines.append("")
            lines.append("Notes:")
            lines.extend(notes)
        lines.append("")
        lines.append(
            "Correlations use local-currency simple returns on common trading dates; different market calendars "
            "are aligned by date without filling missing sessions."
        )
    return lines


def _key_differences(result: dict[str, Any]) -> list[str]:
    lines = _section_heading(10, "Key Differences")
    differences = (result.get("comparison_results") or {}).get("key_differences") or []
    if not differences:
        lines.append(
            "No material differences were flagged by the deterministic materiality screens, or insufficient "
            "comparable data was available. Materiality thresholds are described in "
            "`references/comparison_methods.md`."
        )
        return lines
    lines.append(
        "The following factual differences met the deterministic materiality screens. Each item separates the "
        "factual observation from a neutral interpretation prompt; none of these items is a recommendation."
    )
    lines.append("")
    for index, item in enumerate(differences, start=1):
        lines.append(
            f"{index}. **{_escape(item.get('label') or item.get('metric'))}** "
            f"({_escape(str(item.get('category') or '').replace('_', ' '))})"
        )
        lines.append(f"   - Factual observation: {_escape(item.get('observation'))}")
        lines.append(f"   - Interpretation prompt (not advice): {_escape(item.get('interpretation'))}")
        if item.get("caveats"):
            lines.append("   - Caveats: " + "; ".join(_escape(caveat) for caveat in item["caveats"]))
    return lines


def _data_quality(result: dict[str, Any]) -> list[str]:
    lines = _section_heading(11, "Data Quality and Limitations")
    validation = result.get("validation") or {}
    summary = validation.get("summary") or {}
    lines.append(
        f"Validation summary: {summary.get('error', 0)} error(s), {summary.get('warning', 0)} warning(s), "
        f"{summary.get('info', 0)} informational message(s)."
    )
    issues = validation.get("issues") or []
    if issues:
        lines.append("")
        lines.append("### Validation and data-quality issues")
        for item in issues:
            prefix = f"[{_escape(item.get('ticker'))}] " if item.get("ticker") else ""
            lines.append(
                f"- **{_escape(item.get('severity'))} / {_escape(item.get('code'))}**: {prefix}{_escape(item.get('message'))}"
            )
    warnings = result.get("warnings") or []
    if warnings:
        lines.append("")
        lines.append("### Warnings")
        for warning in warnings:
            lines.append(f"- {_escape(warning)}")
    missing = result.get("missing_data") or []
    if missing:
        lines.append("")
        lines.append("### Missing data")
        for item in missing:
            scope = _escape(item.get("scope"))
            ticker = _escape(item.get("ticker")) if item.get("ticker") else "global"
            field = _escape(item.get("field")) if item.get("field") else "n/a"
            lines.append(
                f"- **{ticker}** ({scope}, {field}): {_escape(item.get('reason'))}"
            )
    limitations = result.get("limitations") or []
    if limitations:
        lines.append("")
        lines.append("### Limitations")
        for limitation in limitations:
            lines.append(f"- {_escape(limitation)}")
    assumptions = result.get("calculation_assumptions") or []
    if assumptions:
        lines.append("")
        lines.append("### Calculation assumptions and conventions")
        for assumption in assumptions:
            lines.append(f"- {_escape(assumption)}")
    return lines


def _licensing_value(value: Any) -> str:
    if value is None:
        return "unknown"
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _sources_and_methodology(result: dict[str, Any], tickers: list[str]) -> list[str]:
    lines = _section_heading(12, "Sources and Methodology")
    sources = result.get("data_sources") or {}
    lines.append("### Data sources")
    for scope, label in (
        ("financial_statements", "Financial statements"),
        ("market_snapshots", "Market snapshots"),
        ("price_history", "Historical prices"),
        ("benchmarks", "Benchmarks"),
    ):
        section = sources.get(scope) or {}
        rows = []
        for ticker in tickers:
            meta = section.get(ticker) or {}
            if not meta or meta.get("status") == "not_requested":
                continue
            rows.append(f"- **{_escape(ticker)}**: " + ", ".join(
                f"{key}={_escape(value)}" for key, value in meta.items() if value is not None
            ))
        if rows:
            lines.append(f"- **{label}**:")
            lines.extend("  " + row for row in rows)
    fx_rates = sources.get("fx_rates") or []
    if fx_rates:
        lines.append("- **FX rates (user-supplied)**:")
        for record in fx_rates:
            lines.append(
                f"  - 1 {_escape(record.get('source_currency'))} = {record.get('rate')} "
                f"{_escape(record.get('target_currency'))} as of {_escape(record.get('rate_date'))} "
                f"(source: {_escape(record.get('source'))}; direction: source_to_target)."
            )
    lines.append("")
    lines.append("### Methodology")
    lines.append("")
    lines.append(
        "- Financial statement parsing, normalization, validation, ratios and trends are delegated to the "
        "Financial Statement Analyzer (no duplicate parser or ratio formulas)."
    )
    lines.append(
        "- Registered ratio and risk calculations are executed through the Financial Calculator "
        "(`Calculator.calculate`). Comparison-specific valuation, return and comparison logic lives in the "
        "Stock Comparison Python package."
    )
    lines.append(
        "- All values are deterministic outputs from user-supplied local files; no market data is fetched, "
        "no forecasts are generated and no currency is converted without an explicit user-provided FX record."
    )
    lines.append(
        "- Reported figures are facts from the supplied data; ratios, returns, risk statistics and differences "
        "are calculations; interpretation prompts are analytical framing and not investment recommendations."
    )
    licensing = result.get("licensing") or {}
    metadata = licensing.get("metadata") or []
    lines.append("")
    lines.append("### Licensing metadata")
    lines.append("")
    if metadata:
        lines.append("| Scope | Ticker | Source name | License | Usage scope | Redistribution allowed | Commercial use allowed | License verified | Status |")
        lines.append("|---|---|---|---|---|---|---|---|---|")
        for record in metadata:
            lines.append(
                "| "
                + " | ".join(
                    _escape(_licensing_value(record.get(field))) for field in (
                        "scope", "ticker", "source_name", "license_name", "usage_scope",
                        "redistribution_allowed", "commercial_use_allowed", "license_verified", "status",
                    )
                )
                + " |"
            )
    else:
        lines.append("No licensing metadata was supplied; all licensing fields remain unknown.")
    lines.append("")
    lines.append(f"> {licensing.get('notice') or 'Users are responsible for ensuring they have the rights to process and share their supplied datasets.'}")
    return lines


def build_markdown(result: dict[str, Any]) -> str:
    """Render a Stock Comparison result as a Markdown report."""
    companies = result.get("companies") or []
    tickers = [item.get("ticker") for item in companies]
    scope = result.get("analysis_scope") or {}
    lines: list[str] = ["# Stock Comparison Report", ""]
    lines.extend(_executive_summary(result))
    lines.extend(_company_overview(result))
    if scope.get("fundamentals"):
        comparisons = result.get("financial_comparisons") or {}
        profitability = comparisons.get("profitability") or {}
        liquidity = comparisons.get("liquidity") or {}
        leverage = comparisons.get("leverage") or {}
        cash_flow = comparisons.get("cash_flow") or {}
        efficiency = comparisons.get("efficiency") or {}
        financial_rows = [
            profitability.get("revenue"),
            profitability.get("revenue_growth"),
            efficiency.get("asset_turnover"),
            efficiency.get("receivables_turnover"),
            efficiency.get("inventory_turnover"),
        ]
        lines.extend(_fundamental_section(
            result, 3, "Financial Performance Comparison",
            [row for row in financial_rows if row], tickers,
        ))
        lines.extend(_fundamental_section(
            result, 4, "Profitability Comparison",
            [
                row for row in (
                    profitability.get("gross_margin"),
                    profitability.get("operating_margin"),
                    profitability.get("net_margin"),
                    profitability.get("roa"),
                    profitability.get("roe"),
                ) if row
            ],
            tickers,
        ))
        lines.extend(_fundamental_section(
            result, 5, "Liquidity and Leverage Comparison",
            [
                row for row in (
                    liquidity.get("current_ratio"),
                    liquidity.get("quick_ratio"),
                    liquidity.get("cash_ratio"),
                    leverage.get("debt_to_equity"),
                    leverage.get("debt_to_assets"),
                    leverage.get("interest_coverage"),
                ) if row
            ],
            tickers,
        ))
        lines.extend(_fundamental_section(
            result, 6, "Cash Flow Comparison",
            [
                row for row in (
                    cash_flow.get("operating_cash_flow"),
                    cash_flow.get("free_cash_flow"),
                    cash_flow.get("cash_flow_growth"),
                    cash_flow.get("cash_conversion"),
                ) if row
            ],
            tickers,
        ))
        lines.extend(_valuation_section(result, tickers))
    if scope.get("historical_performance"):
        lines.extend(_historical_section(result, tickers))
        lines.extend(_risk_section(result, tickers))
    lines.extend(_key_differences(result))
    lines.extend(_data_quality(result))
    lines.extend(_sources_and_methodology(result, tickers))
    lines.append("")
    return "\n".join(lines).replace("\n\n\n", "\n\n").rstrip() + "\n"
