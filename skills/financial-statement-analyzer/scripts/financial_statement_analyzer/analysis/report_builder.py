"""JSON and Markdown report generation for analysis results.

The Markdown report follows the documented 10-section structure and keeps
numerical findings separate from narrative interpretation: values, ratios and
signals are rendered directly from the structured result.
"""
from __future__ import annotations

import json
from typing import Any

from ..models import STATEMENT_TITLES, STATEMENT_TYPES
from ..normalization.field_mapping import FIELD_SPECS

_DISPLAY_ORDER = {
    "income_statement": [
        "revenue", "cost_of_revenue", "gross_profit", "research_and_development_expenses",
        "selling_and_marketing_expenses", "general_and_administrative_expenses",
        "selling_general_and_administrative_expenses", "operating_expenses", "operating_income",
        "interest_expense", "interest_income", "income_before_tax", "income_tax_expense", "net_income",
        "profit_attributable_to_owners", "basic_eps", "diluted_eps",
    ],
    "balance_sheet": [
        "cash_and_cash_equivalents", "restricted_cash", "short_term_investments", "accounts_receivable",
        "inventory", "current_assets", "non_current_assets", "total_assets", "accounts_payable",
        "short_term_debt", "long_term_debt", "total_debt", "current_liabilities", "non_current_liabilities",
        "total_liabilities", "equity_attributable_to_owners", "non_controlling_interests", "total_equity",
        "total_liabilities_and_equity",
    ],
    "cash_flow": [
        "operating_cash_flow", "investing_cash_flow", "financing_cash_flow", "capital_expenditure",
        "depreciation_and_amortization", "dividends_paid", "share_repurchases", "net_change_in_cash",
        "effect_of_exchange_rate_on_cash", "cash_beginning_of_period", "cash_end_of_period",
    ],
}

_FIELD_LABELS = {
    "total_debt": "Total Debt",
    "free_cash_flow": "Free Cash Flow",
    "roa": "Return on Assets (ROA)",
    "roe": "Return on Equity (ROE)",
    "dupont": "DuPont ROE",
    "debt_to_equity": "Debt-to-Equity",
    "debt_to_assets": "Debt-to-Assets",
    "current_ratio": "Current Ratio",
    "quick_ratio": "Quick Ratio",
    "cash_ratio": "Cash Ratio",
    "gross_margin": "Gross Margin",
    "operating_margin": "Operating Margin",
    "net_margin": "Net Profit Margin",
    "equity_multiplier": "Equity Multiplier (period-end)",
    "interest_coverage": "Interest Coverage",
    "asset_turnover": "Asset Turnover",
    "receivables_turnover": "Receivables Turnover",
    "inventory_turnover": "Inventory Turnover",
}


def _label(field: str, entry: dict[str, Any] | None = None) -> str:
    if field in _FIELD_LABELS:
        return _FIELD_LABELS[field]
    spec = FIELD_SPECS.get(field)
    if spec:
        return spec.label
    if entry and entry.get("label"):
        return entry["label"]
    return field.replace("_", " ").title()


def _fmt_ratio_entry(entry: dict[str, Any] | None) -> str:
    if not entry or entry.get("status") != "computed" or entry.get("value") is None:
        return "n/a"
    value = entry["value"]
    display = entry.get("display", "multiple")
    if display == "percent":
        return f"{value * 100:,.2f}%"
    if display == "multiple":
        return f"{value:,.2f}x"
    return f"{value:,.0f}"


def _fmt_metric(result: dict[str, Any], statement_type: str, entry: dict[str, Any] | None) -> str:
    if not entry or entry.get("status") != "computed" or entry.get("value") is None:
        return "n/a"
    value = entry["value"]
    display = entry.get("display", "multiple")
    if display == "currency":
        statement = result["statements"].get(statement_type, {})
        scale = statement.get("unit_scale") or 1.0
        return f"{value / scale:,.0f}"
    if display == "percent":
        return f"{value * 100:,.2f}%"
    return f"{value:,.2f}x"


def _fmt_statement_value(statement: dict[str, Any], entry: dict[str, Any], value: float) -> str:
    scale = statement.get("unit_scale") or 1.0
    if entry.get("unit") == "currency per share":
        # Per-share values are already expressed in currency per share (never unit-scaled).
        amount = value
        text = f"{amount:,.4f}".rstrip("0")
        decimals = len(text.split(".")[1]) if "." in text else 0
        if decimals < 2:
            text = f"{amount:,.2f}"
        return text
    amount = value / scale
    if float(amount).is_integer():
        return f"{amount:,.0f}"
    return f"{amount:,.2f}"


def _table(headers: list[str], rows: list[list[str]]) -> list[str]:
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    for row in rows:
        lines.append("| " + " | ".join(row) + " |")
    return lines


def _period_ids(result: dict[str, Any]) -> list[str]:
    return [period["id"] for period in result.get("periods", [])]


def _section_overview(result: dict[str, Any]) -> list[str]:
    company = result.get("company", {})
    document = result.get("document", {})
    lines = ["## 1. Company Overview", ""]
    rows = [
        ["Company name", company.get("name") or "n/a"],
        ["Ticker", company.get("ticker") or "n/a"],
        ["Listing market", company.get("listing_market") or "n/a"],
        ["Accounting standard", company.get("accounting_standard") or "unknown"],
        ["Accounting adapter", company.get("accounting_adapter") or "n/a"],
        ["Reporting currency", company.get("reporting_currency") or "n/a"],
        ["Reporting unit", f"{company.get('reporting_unit') or 'units'} (scale x{company.get('unit_scale') or 1:g})"],
        ["Fiscal year end", company.get("fiscal_year_end") or "n/a"],
        ["Source document", f"{document.get('file_name')} ({document.get('file_format')})"],
        ["Document pages", str(document.get("page_count") or "n/a")],
    ]
    lines.extend(_table(["Item", "Value"], rows))
    lines.append("")
    evidence = company.get("accounting_standard_evidence") or []
    if evidence:
        snippets = "; ".join(f"page {item.get('page')}: '{item.get('phrase')}'" for item in evidence)
        lines.append(f"Accounting standard evidence: {snippets}.")
    else:
        lines.append("Accounting standard evidence: none identified from document disclosures.")
    periods = result.get("periods", [])
    if periods:
        lines.append("")
        lines.append("Reporting periods (flow statements cover the period; balance sheet values are point-in-time at period end):")
        for period in periods:
            statements = ", ".join(period.get("statements", [])) or "none"
            lines.append(
                f"- {period['id']}: end date {period.get('end_date') or 'n/a'}, period type {period.get('period_type', 'annual')}, statements: {statements}"
            )
    narrative = result.get("narrative_sections") or []
    if narrative:
        lines.append("")
        lines.append("Narrative sections located (for context only; not used to adjust values):")
        for section in narrative:
            location = ", ".join(section.get("page_ranges", [])) or ", ".join(section.get("sheets", []))
            lines.append(f"- {section['title']}: {location or 'n/a'}")
    lines.append("")
    return lines


def _section_data_summary(result: dict[str, Any]) -> list[str]:
    lines = ["## 2. Financial Data Summary", ""]
    company = result.get("company", {})
    lines.append(
        f"Amounts are shown in the reporting unit detected for each statement ({company.get('reporting_currency') or 'currency n/a'}); "
        "values marked * are derived from reported fields by explicit identities. `n/a` means the field was not reported or not mapped (never assumed)."
    )
    lines.append("")
    periods_by_statement: dict[str, list[str]] = {}
    for statement_type in STATEMENT_TYPES:
        statement = result["statements"].get(statement_type)
        title = STATEMENT_TITLES[statement_type]
        lines.append(f"### {title}")
        lines.append("")
        if not statement:
            lines.append(f"{title} was not located in the document.")
            lines.append("")
            continue
        period_ids = statement.get("periods") or _period_ids(result)
        periods_by_statement[statement_type] = period_ids
        fields = statement.get("fields", {})
        order = [name for name in _DISPLAY_ORDER[statement_type] if name in fields]
        order.extend(name for name in fields if name not in order)
        if not order:
            lines.append("No canonical fields were extracted for this statement.")
        else:
            headers = ["Field (reported unit)"] + period_ids
            rows = []
            for name in order:
                entry = fields[name]
                display_name = _label(name, entry) + (" *" if entry.get("status") == "derived" else "")
                row = [display_name]
                for pid in period_ids:
                    value = entry.get("values", {}).get(pid)
                    row.append("n/a" if value is None else _fmt_statement_value(statement, entry, value))
                rows.append(row)
            lines.extend(_table(headers, rows))
        currency = statement.get("currency") or "n/a"
        lines.append("")
        locations = []
        if statement.get("source_pages"):
            locations.append("PDF pages " + ", ".join(str(p) for p in statement["source_pages"]))
        if statement.get("source_sheets"):
            locations.append("sheets " + ", ".join(statement["source_sheets"]))
        lines.append(
            f"Unit: {statement.get('reporting_unit')} (scale x{statement.get('unit_scale'):g}); currency: {currency}; "
            f"sources: {'; '.join(locations) or 'n/a'}."
        )
        lines.append("")
    return lines


def _ratio_table(result: dict[str, Any], category: str, ratio_names: list[str]) -> tuple[list[str], list[str]]:
    periods = _period_ids(result)
    rows = []
    notes = []
    for name in ratio_names:
        row = [_label(name)]
        for pid in periods:
            entry = result.get("ratios", {}).get(pid, {}).get(category, {}).get(name)
            row.append(_fmt_ratio_entry(entry))
            if entry and entry.get("status") == "skipped":
                reason = entry.get("reason") or "not computed"
                note = f"- {pid} {name}: skipped - {reason}"
                if note not in notes:
                    notes.append(note)
        rows.append(row)
    return _table(["Ratio"] + periods, rows), notes


def _section_profitability(result: dict[str, Any]) -> list[str]:
    lines = ["## 3. Profitability Analysis", ""]
    table_lines, notes = _ratio_table(result, "profitability", ["gross_margin", "operating_margin", "net_margin", "roa", "roe", "dupont"])
    lines.extend(table_lines)
    lines.append("")
    lines.append(
        "DuPont components (ROE = profit margin x asset turnover x equity multiplier; "
        "ROE basis is parent-attributable when available, else consolidated; average balances where available):"
    )
    lines.append("")
    periods = _period_ids(result)
    rows = []
    component_labels = {
        "net_margin": "Profit margin (ROE basis)",
        "asset_turnover": "Asset turnover (average balances)",
        "equity_multiplier": "Equity multiplier (average balances)",
    }
    for name, component_label in component_labels.items():
        row = [component_label]
        for pid in periods:
            dupont = result.get("ratios", {}).get(pid, {}).get("profitability", {}).get("dupont", {})
            component = (dupont.get("components") or {}).get(name)
            row.append(_fmt_ratio_entry(component))
        rows.append(row)
    lines.extend(_table(["Component"] + periods, rows))
    lines.append("")
    if notes:
        lines.append("Skipped ratios:")
        lines.extend(notes)
        lines.append("")
    return lines


def _section_liquidity(result: dict[str, Any]) -> list[str]:
    lines = ["## 4. Liquidity Analysis", ""]
    table_lines, notes = _ratio_table(result, "liquidity", ["current_ratio", "quick_ratio", "cash_ratio"])
    lines.extend(table_lines)
    lines.append("")
    if notes:
        lines.extend(notes)
        lines.append("")
    return lines


def _section_solvency(result: dict[str, Any]) -> list[str]:
    lines = ["## 5. Solvency and Leverage Analysis", ""]
    table_lines, notes = _ratio_table(result, "solvency", ["debt_to_equity", "debt_to_assets", "equity_multiplier", "interest_coverage"])
    lines.extend(table_lines)
    lines.append("")
    if notes:
        lines.extend(notes)
        lines.append("")
    return lines


def _section_cash_flow(result: dict[str, Any]) -> list[str]:
    lines = ["## 6. Cash Flow Analysis", ""]
    periods = _period_ids(result)
    names = [
        ("operating_cash_flow", "Operating cash flow (reported unit)"),
        ("free_cash_flow", "Free cash flow (reported unit)"),
        ("ocf_margin", "OCF margin"),
        ("fcf_margin", "FCF margin"),
        ("cash_conversion", "Cash conversion (OCF / Net income)"),
        ("fcf_conversion", "FCF conversion (FCF / Net income)"),
        ("capex_to_revenue", "Capex to revenue"),
        ("capex_to_ocf", "Capex to OCF"),
    ]
    rows = []
    notes = []
    for name, label in names:
        row = [label]
        for pid in periods:
            entry = result.get("ratios", {}).get(pid, {}).get("cash_flow", {}).get(name)
            row.append(_fmt_metric(result, "cash_flow", entry))
            if entry and entry.get("status") == "skipped":
                note = f"- {pid} {name}: skipped - {entry.get('reason')}"
                if note not in notes:
                    notes.append(note)
        rows.append(row)
    lines.extend(_table(["Metric"] + periods, rows))
    lines.append("")
    if notes:
        lines.extend(notes)
        lines.append("")
    return lines


def _fmt_growth(entry: dict[str, Any] | None) -> str:
    if not entry:
        return "n/a"
    status = entry.get("status")
    if status == "computed":
        return f"{entry['growth_rate'] * 100:+.1f}%"
    if status == "not_comparable":
        return "n/a (not comparable)"
    if status == "not_meaningful":
        return "n/m (negative base)" if "negative" in (entry.get("reason") or "") else "n/m (zero base)"
    return "n/a"


def _fmt_margin_change(entry: dict[str, Any] | None) -> str:
    if not entry:
        return "n/a"
    if entry.get("status") == "not_comparable":
        return "n/a (not comparable)"
    if entry.get("status") != "computed":
        return "n/a"
    return f"{entry['change_percentage_points']:+.1f} pp"


def _section_trends(result: dict[str, Any]) -> list[str]:
    trends = result.get("trends", {})
    lines = ["## 7. Historical Trend Analysis", ""]
    chrono = trends.get("chronological_periods", [])
    if len(chrono) < 2:
        lines.append("At least two comparable periods are required for trend analysis; none were available.")
        lines.append("")
    else:
        pairs = [(chrono[i], chrono[i - 1]) for i in range(1, len(chrono))]
        headers = ["Year-over-year growth"] + [f"{cur} vs {prior}" for cur, prior in pairs]
        growth_fields = [
            "revenue", "gross_profit", "operating_income", "net_income", "cost_of_revenue",
            "operating_cash_flow", "free_cash_flow", "total_assets", "total_equity", "total_debt",
            "accounts_receivable", "inventory",
        ]
        rows = []
        for field in growth_fields:
            entries = {item["period"]: item for item in trends.get("growth", {}).get(field, [])}
            row = [_label(field)]
            for cur, _prior in pairs:
                row.append(_fmt_growth(entries.get(cur)))
            rows.append(row)
        lines.extend(_table(headers, rows))
        lines.append("")
        lines.append(
            "Growth is computed only against a positive prior-period base; 'n/m' marks periods where the percentage is not meaningful "
            "(negative or zero base). Absolute changes are available in the JSON output."
        )
        lines.append("")

        lines.append("### Margin changes (percentage points)")
        lines.append("")
        headers = ["Ratio change"] + [f"{cur} vs {prior}" for cur, prior in pairs]
        rows = []
        for ratio_name in ("gross_margin", "operating_margin", "net_margin", "roa", "roe"):
            entries = {item["period"]: item for item in trends.get("margin_changes", {}).get(ratio_name, [])}
            row = [_label(ratio_name)]
            for cur, _prior in pairs:
                row.append(_fmt_margin_change(entries.get(cur)))
            rows.append(row)
        lines.extend(_table(headers, rows))
        lines.append("")

        lines.append("### Common-size analysis")
        lines.append("")
        periods = _period_ids(result)
        income_items = ["cost_of_revenue", "gross_profit", "research_and_development_expenses", "operating_income", "net_income"]
        balance_items = ["cash_and_cash_equivalents", "accounts_receivable", "inventory", "current_assets", "total_debt", "total_liabilities", "total_equity"]
        rows = []
        for field in income_items:
            row = [f"Income: {_label(field)} (% of revenue)"]
            for pid in periods:
                ratio = trends.get("common_size", {}).get(pid, {}).get("income_statement", {}).get("ratios", {}).get(field)
                row.append("n/a" if ratio is None else f"{ratio * 100:.1f}%")
            rows.append(row)
        for field in balance_items:
            row = [f"Balance: {_label(field)} (% of total assets)"]
            for pid in periods:
                ratio = trends.get("common_size", {}).get(pid, {}).get("balance_sheet", {}).get("ratios", {}).get(field)
                row.append("n/a" if ratio is None else f"{ratio * 100:.1f}%")
            rows.append(row)
        lines.extend(_table(["Common-size item"] + periods, rows))
        lines.append("")

        lines.append("### Compound annual growth rate (CAGR)")
        lines.append("")
        rows = []
        for field in ("revenue", "operating_income", "net_income", "operating_cash_flow", "free_cash_flow", "total_assets"):
            entry = trends.get("cagr", {}).get(field, {})
            if entry.get("status") == "computed":
                years = entry.get("years")
                unit = "year" if years == 1 else "years"
                detail = f"{entry['value'] * 100:+.1f}% ({entry.get('start_period')} to {entry.get('end_period')}, {years} {unit})"
            else:
                detail = f"n/a - {entry.get('reason') or 'not available'}"
            rows.append([_label(field), detail])
        lines.extend(_table(["Field", "CAGR"], rows))
        lines.append("")
    return lines


def _section_strengths(result: dict[str, Any]) -> list[str]:
    lines = ["## 8. Key Financial Strengths", ""]
    positive = [item for item in result.get("observations", []) if item.get("direction") == "positive"]
    if not positive:
        lines.append("_No positive signals were detected by the deterministic rules._")
    else:
        for item in positive:
            lines.append(f"- **{item['period']} - {item['code']}**: {item['message']}")
    lines.append("")
    return lines


def _section_risks(result: dict[str, Any]) -> list[str]:
    lines = ["## 9. Potential Financial Risks", ""]
    risks = [item for item in result.get("observations", []) if item.get("direction") in ("negative", "watch")]
    if not risks:
        lines.append("_No negative or watch signals were detected by the deterministic rules._")
    else:
        for item in risks:
            lines.append(f"- **{item['period']} - {item['code']}** ({item.get('severity')}): {item['message']}")
        lines.append("")
        lines.append(
            "_These are deterministic signals computed from reported figures and are not predictions, allegations or conclusions of fraud or insolvency._"
        )
    neutral = [item for item in result.get("observations", []) if item.get("direction") == "neutral"]
    if neutral:
        lines.append("")
        lines.append("### Neutral Observations")
        lines.append("")
        for item in neutral:
            lines.append(f"- **{item['period']} - {item['code']}**: {item['message']}")
    lines.append("")
    return lines


def _section_limitations(result: dict[str, Any]) -> list[str]:
    lines = ["## 10. Data Limitations and Sources", ""]
    document = result.get("document", {})
    lines.append(f"- Source file: `{document.get('file_name')}` ({document.get('file_format')}), SHA-256 `{document.get('sha256') or 'n/a'}`.")
    lines.append("")

    validation = result.get("validation", {})
    summary = validation.get("summary", {})
    lines.append("### Validation results")
    lines.append("")
    lines.append(
        f"Summary: {summary.get('pass', 0)} pass, {summary.get('fail', 0)} fail, {summary.get('warning', 0)} warning, "
        f"{summary.get('skipped', 0)} skipped (of {summary.get('total', 0)} checks)."
    )
    lines.append("")
    for check in validation.get("checks", []):
        period = check.get("period") or "all"
        lines.append(f"- [{check['status']}] `{check['check']}` ({period}): {check['message']}")
    lines.append("")

    lines.append("### Missing data")
    lines.append("")
    missing = result.get("missing_data", [])
    by_statement: dict[str, list[dict[str, Any]]] = {}
    for item in missing:
        by_statement.setdefault(item["statement"], []).append(item)
    for statement_type in STATEMENT_TYPES:
        items = by_statement.get(statement_type, [])
        title = STATEMENT_TITLES[statement_type]
        if not items:
            lines.append(f"- {title}: no missing canonical fields across the identified periods.")
            continue
        if items[0].get("field") is None:
            lines.append(f"- {title}: statement not located in the document.")
            continue
        grouped: dict[str, list[str]] = {}
        for item in items:
            grouped.setdefault(item["field"], []).append(str(item.get("period")))
        description = ", ".join(f"{field} ({'/'.join(periods)})" for field, periods in grouped.items())
        lines.append(f"- {title}: {description}")
    lines.append("")

    lines.append("### Warnings")
    lines.append("")
    warnings = result.get("warnings") or []
    if warnings:
        for warning in warnings:
            lines.append(f"- {warning}")
    else:
        lines.append("- None.")
    lines.append("")

    lines.append("### Limitations")
    lines.append("")
    for limitation in result.get("limitations", []):
        lines.append(f"- {limitation}")
    lines.append("")
    return lines


def build_markdown(result: dict[str, Any]) -> str:
    """Render the full 10-section Markdown financial analysis report."""
    company = result.get("company", {})
    title_name = company.get("name") or result.get("document", {}).get("file_name") or "Company"
    header = [
        f"# {title_name} - Financial Statement Analysis Report",
        "",
        f"_Schema {result.get('schema_version')}; generated {result.get('generated_at') or 'n/a'} by the deterministic Financial Statement Analyzer._",
        "",
    ]
    lines: list[str] = []
    lines.extend(header)
    lines.extend(_section_overview(result))
    lines.extend(_section_data_summary(result))
    lines.extend(_section_profitability(result))
    lines.extend(_section_liquidity(result))
    lines.extend(_section_solvency(result))
    lines.extend(_section_cash_flow(result))
    lines.extend(_section_trends(result))
    lines.extend(_section_strengths(result))
    lines.extend(_section_risks(result))
    lines.extend(_section_limitations(result))
    return "\n".join(lines).rstrip() + "\n"


def build_json(result: dict[str, Any], *, indent: int = 2) -> str:
    return json.dumps(result, ensure_ascii=False, indent=indent, allow_nan=False)
