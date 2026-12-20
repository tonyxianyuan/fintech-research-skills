"""Deterministic JSON and Markdown report builder for the Financial Research Assistant.

Reports are generated only from validated structured results. Sections without
supporting evidence are omitted, quantitative statements come from evidence
records or deterministic comparison findings, and facts, calculations and
relative observations are clearly separated. No investment recommendations
are generated.
"""
from __future__ import annotations

import json
from typing import Any

from .models import (
    DATA_USAGE_NOTICE,
    DISPLAY_CURRENCY,
    DISPLAY_MULTIPLE,
    DISPLAY_NUMBER,
    DISPLAY_PERCENT,
    LICENSING_FIELDS,
    ReportVerificationError,
    data_source_is_supplied,
    is_finite_number,
)
from .validator import assert_json_safe, verify_result


# ============================================================================
# Formatting helpers (also used when generating finding statements)
# ============================================================================

def format_calculation_value(value: Any, unit: str | None = None) -> str:
    """Format a Financial Calculator output value without losing its unit context."""
    if not is_finite_number(value):
        return "n/a"
    number = float(value)
    if not unit:
        return f"{number:.6g}"
    text = str(unit).strip()
    lowered = text.lower()
    if "decimal" in lowered:
        return f"{number:.6g} ({number * 100:.2f}%)"
    if "count" in lowered:
        if abs(number - round(number)) <= 1e-9:
            return str(int(round(number)))
        return f"{number:.6g}"
    if "currency" in lowered:
        return f"{number:,.2f}"
    return f"{number:.6g} {text}"


def format_metric_value(
    value: Any,
    display: str | None = None,
    unit: str | None = None,
    currency: str | None = None,
) -> str:
    """Format one evidence value according to its display convention."""
    if not is_finite_number(value):
        return "n/a"
    number = float(value)
    if display == DISPLAY_PERCENT:
        return f"{number * 100:.2f}%"
    if display == DISPLAY_MULTIPLE:
        return f"{number:.2f}x"
    if display == DISPLAY_CURRENCY:
        suffix = " per share" if unit == "currency_per_share" else ""
        return f"{currency or 'units'} {number:,.2f}{suffix}"
    if display == DISPLAY_NUMBER:
        return f"{number:.4f}"
    return format_calculation_value(number, unit)


def format_difference(
    value: Any,
    display: str | None = None,
    currency: str | None = None,
) -> str:
    """Format an absolute difference between two metric values."""
    if not is_finite_number(value):
        return "n/a"
    number = float(value)
    if display == DISPLAY_PERCENT:
        return f"{number * 100:+.2f} pp"
    if display == DISPLAY_MULTIPLE:
        return f"{number:+.2f}x"
    if display == DISPLAY_CURRENCY:
        sign = "+" if number >= 0 else "-"
        return f"{sign}{currency or 'units'} {abs(number):,.2f}"
    if display == DISPLAY_NUMBER:
        return f"{number:+.4f}"
    return f"{number:+.6g}"


def _cell(value: Any) -> str:
    if value is None:
        return "-"
    text = str(value).replace("\r", " ").replace("\n", " ").replace("|", "\\|")
    return text if text.strip() else "-"


def _yes_no(value: Any) -> str:
    return "yes" if bool(value) else "no"


def _display_boolean(value: Any, *, supplied_label: str = "unknown") -> str:
    if value is True:
        return "true"
    if value is False:
        return "false"
    return supplied_label


def _evidence_records(result: dict[str, Any]) -> list[dict[str, Any]]:
    evidence = result.get("evidence")
    return [item for item in evidence if isinstance(item, dict)] if isinstance(evidence, list) else []


def _finding_records(result: dict[str, Any]) -> list[dict[str, Any]]:
    findings = result.get("findings")
    return [item for item in findings if isinstance(item, dict)] if isinstance(findings, list) else []


def _format_evidence_value(record: dict[str, Any]) -> str:
    if record.get("type") == "calculated_metric":
        return format_calculation_value(record.get("value"), record.get("unit"))
    return format_metric_value(
        record.get("value"),
        record.get("display"),
        record.get("unit"),
        record.get("currency"),
    )


def _evidence_table(records: list[dict[str, Any]]) -> list[str]:
    ordered = sorted(
        records,
        key=lambda item: (
            str(item.get("metric") or ""),
            str(item.get("company") or ""),
            str(item.get("period") or ""),
        ),
    )
    lines = [
        "| Metric | Company | Period | Value | Method |",
        "| --- | --- | --- | --- | --- |",
    ]
    for record in ordered:
        company = record.get("company") or record.get("company_name") or "market"
        method = record.get("calculator") or record.get("method") or "-"
        lines.append(
            "| " + " | ".join([
                _cell(record.get("label") or record.get("metric")),
                _cell(company),
                _cell(record.get("period")),
                _cell(_format_evidence_value(record)),
                _cell(method),
            ]) + " |"
        )
    return lines


def _select_evidence(
    records: list[dict[str, Any]],
    *,
    types: tuple[str, ...] | None = None,
    categories: tuple[str, ...] | None = None,
    metrics_in: set[str] | None = None,
    metrics_not_in: set[str] | None = None,
    computed_only: bool = True,
    company_required: bool = False,
) -> list[dict[str, Any]]:
    selected: list[dict[str, Any]] = []
    for record in records:
        if computed_only and record.get("status") != "computed":
            continue
        if types is not None and record.get("type") not in types:
            continue
        if categories is not None and record.get("category") not in categories:
            continue
        metric = record.get("metric")
        if metrics_in is not None and metric not in metrics_in:
            continue
        if metrics_not_in is not None and metric in metrics_not_in:
            continue
        if company_required and not record.get("company"):
            continue
        selected.append(record)
    return selected


# ============================================================================
# Report sections
# ============================================================================

_STATUS_EXPLANATION = {
    "completed": "All requested analysis modules completed.",
    "partial": "Some requested analysis modules completed while others were skipped or failed; results are limited to completed modules.",
    "failed": "The research workflow could not produce a usable result; structured errors are listed below.",
    "needs_input": "Required inputs are missing; supply the missing inputs and run the workflow again.",
}


def _section_executive_summary(result: dict[str, Any]) -> list[str]:
    status = result.get("status")
    lines = [
        f"- Request ID: {_cell(result.get('request_id'))}",
        f"- Task type: {_cell(result.get('task_type'))}",
        f"- Status: **{_cell(status)}** - {_STATUS_EXPLANATION.get(status, 'Status is not recognized.')}",
    ]
    companies = result.get("companies") if isinstance(result.get("companies"), list) else []
    if companies:
        labels = []
        for item in companies:
            if not isinstance(item, dict):
                continue
            ticker = item.get("ticker")
            name = item.get("name")
            labels.append(f"{name} ({ticker})" if name and name != ticker else str(ticker))
        if labels:
            lines.append(f"- Companies: {', '.join(labels)}")
    completed = result.get("completed_modules") or []
    skipped = result.get("skipped_modules") or []
    failed = result.get("failed_modules") or []
    lines.append(
        "- Modules: completed = "
        + (", ".join(completed) if completed else "none")
        + "; skipped = "
        + (", ".join(skipped) if skipped else "none")
        + "; failed = "
        + (", ".join(failed) if failed else "none")
    )
    findings = _finding_records(result)
    supported = [f for f in findings if f.get("status") == "supported"]
    lines.append("")
    if supported:
        lines.append("Evidence-backed findings:")
        lines.append("")
        for finding in supported[:5]:
            lines.append(f"- **{_cell(finding.get('finding_id'))}**: {_cell(finding.get('statement'))}")
        if len(supported) > 5:
            lines.append(
                f"- {len(supported) - 5} additional supported finding(s) are presented in the sections below."
            )
    else:
        lines.append("No supported quantitative findings were produced.")
    missing_inputs = result.get("missing_inputs") or []
    if missing_inputs:
        lines.append("")
        lines.append("Missing inputs: " + ", ".join(_cell(item) for item in missing_inputs))
    errors = result.get("errors") or []
    if errors:
        lines.append("")
        lines.append("Errors:")
        for err in errors[:5]:
            if isinstance(err, dict):
                lines.append(f"- `{_cell(err.get('code'))}`: {_cell(err.get('message'))}")
    lines.append("")
    lines.append(
        "This report contains reported facts, deterministic calculations and clearly labelled relative "
        "observations. It contains no investment recommendation, forecast or price target."
    )
    return lines


def _section_scope(result: dict[str, Any]) -> list[str]:
    lines = [
        f"- Research task: `{_cell(result.get('task_type'))}`",
        f"- Status: `{_cell(result.get('status'))}`",
    ]
    execution = result.get("execution") if isinstance(result.get("execution"), dict) else {}
    modules = execution.get("modules") if isinstance(execution.get("modules"), dict) else {}
    if modules:
        lines.append("")
        lines.append("| Module | Execution status | Note |")
        lines.append("| --- | --- | --- |")
        for name, state in modules.items():
            if not isinstance(state, dict):
                continue
            note = state.get("reason")
            missing = state.get("missing_inputs") or []
            if missing and not note:
                note = "Missing: " + ", ".join(str(item) for item in missing)
            lines.append(
                "| " + " | ".join([
                    _cell(name),
                    _cell(state.get("status")),
                    _cell(note),
                ]) + " |"
            )
    else:
        lines.append("- Analysis modules: none executed.")
    data_sources = result.get("data_sources") if isinstance(result.get("data_sources"), dict) else {}
    supplied: list[str] = []
    for key, value in data_sources.items():
        if key == "fx_rates":
            if isinstance(value, list) and value:
                supplied.append(f"fx_rates ({len(value)} record(s))")
            continue
        if not isinstance(value, dict):
            continue
        if key in ("financial_statements", "market_snapshots", "price_history", "benchmarks"):
            tickers = [
                str(ticker)
                for ticker, record in value.items()
                if data_source_is_supplied(record)
            ]
            if tickers:
                supplied.append(f"{key} ({', '.join(tickers)})")
        elif key == "calculation_inputs":
            supplied.append(f"calculation_inputs ({value.get('calculation', 'supplied in plan')})")
    if supplied:
        lines.append("- Local data supplied: " + "; ".join(supplied))
    else:
        lines.append("- Local data supplied: none.")
    lines.extend([
        "",
        "Methodology: deterministic Python execution through registered capabilities only. The planner "
        "validated the research plan and local file paths; the executor invoked the existing Financial "
        "Calculator, Financial Statement Analyzer and/or Stock Comparison public APIs; the validator and "
        "evidence registry linked every supported finding to recorded evidence before report generation. "
        "No LLM was invoked and no network request was made by the package.",
    ])
    return lines


def _section_company_overview(result: dict[str, Any]) -> list[str]:
    companies = result.get("companies") if isinstance(result.get("companies"), list) else []
    rows = [item for item in companies if isinstance(item, dict)]
    if not rows:
        return []
    lines = [
        "All fields below are taken from the supplied plan, analyzer metadata or Stock Comparison result; "
        "unknown values remain unknown and no company description is generated.",
        "",
        "| Company | Market | Accounting standard | Reporting currency | Fiscal year end | Reporting periods | Data available |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for item in rows:
        name = item.get("name")
        ticker = item.get("ticker")
        company_label = f"{name} ({ticker})" if name and name != ticker else str(ticker)
        periods = item.get("periods")
        periods_text = ", ".join(str(p) for p in periods) if isinstance(periods, list) and periods else "-"
        availability = item.get("data_available") if isinstance(item.get("data_available"), dict) else {}
        avail_parts = []
        mapping = (
            ("financial_statements", "financial statements"),
            ("market_snapshot", "market snapshot"),
            ("price_history", "price history"),
            ("benchmark", "benchmark"),
        )
        for key, label in mapping:
            if key in availability:
                avail_parts.append(f"{label}: {_yes_no(availability.get(key))}")
        lines.append(
            "| " + " | ".join([
                _cell(company_label),
                _cell(item.get("market") or "unknown"),
                _cell(item.get("accounting_standard") or "unknown"),
                _cell(item.get("reporting_currency") or "unknown"),
                _cell(item.get("fiscal_year_end") or "unknown"),
                _cell(periods_text),
                _cell("; ".join(avail_parts) if avail_parts else "not recorded"),
            ]) + " |"
        )
    return lines


def _section_calculation_results(records: list[dict[str, Any]]) -> list[str]:
    calculated = _select_evidence(records, types=("calculated_metric",), computed_only=True)
    if not calculated:
        return []
    lines = [
        "Deterministic Financial Calculator outputs for the supplied inputs:",
        "",
        "| Output | Value | Unit | Formula |",
        "| --- | --- | --- | --- |",
    ]
    for record in calculated:
        lines.append(
            "| " + " | ".join([
                _cell(record.get("metric")),
                _cell(_format_evidence_value(record)),
                _cell(record.get("unit")),
                _cell(record.get("formula")),
            ]) + " |"
        )
    return lines


def _section_evidence_table(
    records: list[dict[str, Any]],
    *,
    intro: str,
) -> list[str]:
    if not records:
        return []
    return [intro, "", *_evidence_table(records)]


def _section_comparative(result: dict[str, Any]) -> list[str]:
    findings = _finding_records(result)
    comparative = [
        f for f in findings
        if f.get("type") in ("comparison", "pairwise") and f.get("status") == "supported"
    ]
    hypotheses = [f for f in findings if f.get("type") == "hypothesis"]
    if not comparative and not hypotheses:
        return []
    lines: list[str] = []
    if comparative:
        lines.append(
            "The following comparative statements are generated deterministically from validated evidence "
            "records. They describe factual differences and do not rank investments."
        )
        lines.append("")
        for finding in comparative:
            evidence_ids = ", ".join(str(e) for e in (finding.get("evidence_ids") or []))
            lines.append(
                f"- **{_cell(finding.get('finding_id'))}**: {_cell(finding.get('statement'))} "
                f"(Evidence: {_cell(evidence_ids)})"
            )
        caveats: list[str] = []
        for finding in comparative:
            for limitation in finding.get("limitations") or []:
                if isinstance(limitation, str) and limitation not in caveats:
                    caveats.append(limitation)
        if caveats:
            lines.append("")
            lines.append("Comparison caveats:")
            for caveat in caveats:
                lines.append(f"- {_cell(caveat)}")
    if hypotheses:
        if lines:
            lines.append("")
        lines.append("### Unverified hypotheses")
        lines.append("")
        lines.append(
            "The following statements are explicitly labelled hypotheses. They are not validated findings "
            "and must not be read as facts."
        )
        lines.append("")
        for finding in hypotheses:
            refs = ", ".join(str(e) for e in (finding.get("evidence_ids") or [])) or "none"
            lines.append(
                f"- **{_cell(finding.get('finding_id'))}** (hypothesis): {_cell(finding.get('statement'))} "
                f"(Evidence references: {_cell(refs)})"
            )
    return lines


def _section_relative(result: dict[str, Any], *, finding_type: str, intro: str, empty: bool = True) -> list[str]:
    findings = [
        f for f in _finding_records(result)
        if f.get("type") == finding_type and f.get("status") == "supported"
    ]
    if not findings:
        return []
    lines = [intro, ""]
    for finding in findings:
        evidence_ids = ", ".join(str(e) for e in (finding.get("evidence_ids") or []))
        lines.append(
            f"- **{_cell(finding.get('finding_id'))}**: {_cell(finding.get('statement'))} "
            f"(Evidence: {_cell(evidence_ids)})"
        )
    return lines


def _section_conclusion(result: dict[str, Any]) -> list[str]:
    status = result.get("status")
    findings = _finding_records(result)
    supported = [f for f in findings if f.get("status") == "supported"]
    if status not in ("completed", "partial") or not supported:
        return []
    evidence = _evidence_records(result)
    computed = [e for e in evidence if e.get("status") == "computed"]
    limited = [f for f in findings if f.get("status") == "limited"]
    hypotheses = [f for f in findings if f.get("status") == "hypothesis"]
    completed = result.get("completed_modules") or []
    skipped = result.get("skipped_modules") or []
    failed = result.get("failed_modules") or []
    lines = [
        f"- Research status: `{_cell(status)}`.",
        f"- Completed modules: {', '.join(completed) if completed else 'none'}.",
        f"- Skipped modules: {', '.join(skipped) if skipped else 'none'}; failed modules: {', '.join(failed) if failed else 'none'}.",
        f"- Evidence base: {len(evidence)} evidence record(s) ({len(computed)} computed; "
        f"statuses: {', '.join(f'{k}={v}' for k, v in _status_counts(evidence).items()) or 'none'}).",
        f"- Findings: {len(supported)} supported, {len(limited)} limited, {len(hypotheses)} hypothesis(es).",
        "",
        "Conclusions in this report are limited to the deterministic evidence and findings presented above. "
        "Where evidence is skipped, incomplete or not comparable, no definitive conclusion is drawn. "
        "Relative observations may reflect business model, leverage, accounting measurement, scale or period "
        "differences. The report does not provide investment advice, a valuation opinion, a forecast or a "
        "buy, sell or hold recommendation.",
    ]
    if status == "partial":
        lines.append("")
        lines.append(
            "Some requested modules were not completed; see Data Quality and Limitations for the missing "
            "inputs and the effect on interpretation."
        )
    return lines


def _status_counts(evidence: list[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for record in evidence:
        status = str(record.get("status"))
        counts[status] = counts.get(status, 0) + 1
    return counts


def _split_limitation_prefix(text: str) -> tuple[list[str], str]:
    prefixes: list[str] = []
    remaining = text.strip()
    while remaining.startswith("["):
        end = remaining.find("]")
        if end <= 1:
            break
        prefix = remaining[1:end].strip()
        if not prefix or any(ch in prefix for ch in "[]"):
            break
        prefixes.append(prefix)
        remaining = remaining[end + 1:].lstrip()
    return prefixes, remaining


def _normalized_limitation_body(text: str) -> str:
    body = " ".join(text.split())
    # The assistant and Stock Comparison describe the same offline boundary
    # with different subjects; treat those as one limitation in the report.
    if body.startswith("The assistant operates offline on user-supplied data"):
        body = "The Skill operates offline on user-supplied data" + body[len("The assistant operates offline on user-supplied data"):]
    return body


def _deduplicated_limitations_for_report(limitations: list[Any]) -> list[str]:
    """Merge repeated limitation wording while retaining every distinct point.

    Structured results keep every upstream limitation. The human-readable
    report collapses identical wording across company/upstream prefixes and
    shows the applicable tickers once (for example ``[GH, TEM]``).
    """
    groups: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for item in limitations:
        if not isinstance(item, str) or not item.strip():
            continue
        prefixes, body = _split_limitation_prefix(item)
        if not body:
            continue
        body = _normalized_limitation_body(body)
        key = body.casefold()
        if key not in groups:
            groups[key] = {
                "body": body,
                "tickers": [],
                "scoped": False,
                "unprefixed": False,
            }
            order.append(key)
        entry = groups[key]
        if not prefixes:
            entry["unprefixed"] = True
        for prefix in prefixes:
            if prefix == "stock_comparison":
                entry["scoped"] = True
            elif prefix not in entry["tickers"]:
                entry["tickers"].append(prefix)

    rendered: list[str] = []
    for key in order:
        entry = groups[key]
        tickers = entry["tickers"]
        if tickers:
            prefix = f"[{', '.join(tickers)}] "
        elif entry["scoped"] and not entry["unprefixed"]:
            prefix = "[stock_comparison] "
        else:
            prefix = ""
        rendered.append(prefix + entry["body"])
    return rendered


def _section_data_quality(result: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    status = result.get("status")
    lines.append(f"- Research status: `{_cell(status)}`. {_STATUS_EXPLANATION.get(status, '')}".strip())

    errors = result.get("errors") or []
    if errors:
        lines.append("")
        lines.append("Structured errors:")
        for err in errors:
            if isinstance(err, dict):
                lines.append(f"- `{_cell(err.get('code'))}`: {_cell(err.get('message'))}")

    missing_inputs = result.get("missing_inputs") or []
    if missing_inputs:
        lines.append("")
        lines.append("Missing inputs:")
        for item in missing_inputs:
            lines.append(f"- {_cell(item)}")

    validation = result.get("validation") if isinstance(result.get("validation"), dict) else {}
    input_issues = validation.get("input_issues") or []
    if input_issues:
        lines.append("")
        lines.append("| Field | Input issue |")
        lines.append("| --- | --- |")
        for item in input_issues:
            if isinstance(item, dict):
                lines.append(
                    "| " + " | ".join([
                        _cell(item.get("field")),
                        _cell(f"{item.get('code')}: {item.get('message')}"),
                    ]) + " |"
                )

    evidence = _evidence_records(result)
    not_computed = [e for e in evidence if e.get("status") != "computed"]
    if not_computed:
        ordered = sorted(
            not_computed,
            key=lambda item: (
                str(item.get("company") or ""),
                str(item.get("metric") or ""),
                str(item.get("status") or ""),
            ),
        )
        lines.append("")
        lines.append("Metrics that were not computed (skipped, incomplete, not comparable or invalid input):")
        lines.append("")
        lines.append("| Company | Metric | Status | Reason |")
        lines.append("| --- | --- | --- | --- |")
        for record in ordered:
            lines.append(
                "| " + " | ".join([
                    _cell(record.get("company") or record.get("company_name") or record.get("metric")),
                    _cell(record.get("label") or record.get("metric")),
                    _cell(record.get("status")),
                    _cell(record.get("reason")),
                ]) + " |"
            )

    upstream = validation.get("upstream") if isinstance(validation.get("upstream"), list) else []
    if upstream:
        lines.append("")
        lines.append("Upstream validation records:")
        upstream_lines: list[str] = []
        for item in upstream:
            if not isinstance(item, dict):
                continue
            skill = item.get("skill") or "upstream"
            scope = item.get("scope") or "analysis"
            ticker = item.get("ticker")
            summary = item.get("summary") if isinstance(item.get("summary"), dict) else {}
            prefix = f"{skill} ({scope}" + (f", {ticker}" if ticker else "") + ")"
            if summary:
                summary_text = ", ".join(f"{k}={v}" for k, v in summary.items())
                upstream_lines.append(f"- {prefix}: {summary_text}.")
            failed_checks = item.get("failed_checks") or []
            for check in failed_checks:
                if isinstance(check, dict):
                    check_name = check.get("check") or check.get("code") or "check"
                    check_period = check.get("period")
                    message = check.get("message") or ""
                    period_note = f" [{check_period}]" if check_period else ""
                    upstream_lines.append(f"- {prefix} failed check `{check_name}`{period_note}: {message}")
        lines.extend(upstream_lines or ["- No upstream validation issues were reported."])
    else:
        lines.append("")
        lines.append("- Upstream validation records: none reported.")

    warnings = result.get("warnings") or []
    if warnings:
        lines.append("")
        lines.append("Warnings:")
        for warning in warnings:
            lines.append(f"- {_cell(warning)}")

    limitations = result.get("limitations") or []
    if limitations:
        lines.append("")
        lines.append("Limitations and conventions:")
        for limitation in _deduplicated_limitations_for_report(limitations):
            lines.append(f"- {_cell(limitation)}")

    verification = verify_result(result)
    lines.append("")
    if verification.get("valid"):
        summary = verification.get("summary") if isinstance(verification.get("summary"), dict) else {}
        lines.append(
            "Deterministic report verification passed: "
            f"{summary.get('evidence_count', 0)} evidence record(s) and {summary.get('finding_count', 0)} "
            "finding(s) passed referential-integrity, status and value checks."
        )
    else:
        lines.append("Deterministic report verification failed: " + "; ".join(
            str(err.get("message")) for err in (verification.get("errors") or [])[:5] if isinstance(err, dict)
        ))
    return lines


def _section_sources(result: dict[str, Any]) -> list[str]:
    lines: list[str] = ["### Data sources", ""]
    sources = result.get("sources") if isinstance(result.get("sources"), list) else []
    if sources:
        lines.extend([
            "| Type | Input type | Document / Source | Format | Pages / Sheets | Observation dates | Used for |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ])
        for source in sources:
            if not isinstance(source, dict):
                continue
            document = source.get("document")
            source_name = source.get("source_name")
            if document and source_name and source_name != document:
                source_label = f"{document} / {source_name}"
            else:
                source_label = document or source_name or "(not supplied)"
            pages = source.get("pages") or []
            sheets = source.get("sheets") or []
            page_sheet_parts = []
            if pages:
                page_sheet_parts.append("pages: " + ", ".join(str(p) for p in pages))
            if sheets:
                page_sheet_parts.append("sheets: " + ", ".join(str(s) for s in sheets))
            lines.append(
                "| " + " | ".join([
                    _cell(source.get("type")),
                    _cell(source.get("input_type") or "-"),
                    _cell(source_label),
                    _cell(source.get("file_format") or "-"),
                    _cell("; ".join(page_sheet_parts) if page_sheet_parts else "-"),
                    _cell(", ".join(str(d) for d in source.get("observation_dates") or []) or "-"),
                    _cell(", ".join(str(u) for u in source.get("used_for") or []) or "-"),
                ]) + " |"
            )
    else:
        lines.append(
            "No external datasets were used; inputs were supplied directly in the research plan or workflow."
        )

    lines.append("")
    lines.append("### Methodology and assumptions")
    lines.append("")
    assumptions = result.get("calculation_assumptions") or []
    if assumptions:
        for assumption in assumptions:
            lines.append(f"- {_cell(assumption)}")
    else:
        lines.append("- Deterministic Python execution only; no LLM calls and no network requests.")

    lines.append("")
    lines.append("### Licensing metadata")
    lines.append("")
    licensing = result.get("licensing") if isinstance(result.get("licensing"), dict) else {}
    notice = licensing.get("notice") or DATA_USAGE_NOTICE
    lines.append(str(notice))
    metadata = licensing.get("metadata") if isinstance(licensing.get("metadata"), list) else []
    if metadata:
        lines.append("")
        lines.append(
            "| Scope | Ticker | Source name | License | Usage scope | Redistribution allowed | Commercial use allowed | License verified | Source URL |"
        )
        lines.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
        for record in metadata:
            if not isinstance(record, dict):
                continue
            lines.append(
                "| " + " | ".join([
                    _cell(record.get("scope") or "not supplied"),
                    _cell(record.get("ticker") or "-"),
                    _cell(record.get("source_name") or "unknown"),
                    _cell(record.get("license_name") or "unknown"),
                    _cell(record.get("usage_scope") or "unknown"),
                    _cell(_display_boolean(record.get("redistribution_allowed"))),
                    _cell(_display_boolean(record.get("commercial_use_allowed"))),
                    _cell(_display_boolean(record.get("license_verified"))),
                    _cell(record.get("source_url") or "unknown"),
                ]) + " |"
            )
    else:
        lines.append("")
        lines.append("No licensing metadata was supplied; all licensing fields remain unknown.")
    return lines


# ============================================================================
# Public builders
# ============================================================================

def build_json(result: dict[str, Any], *, indent: int = 2) -> str:
    """Verify and serialize a research result to strict JSON (no NaN/Infinity)."""
    verification = verify_result(result)
    if not verification.get("valid"):
        raise ReportVerificationError(
            "Research result failed deterministic verification; JSON output was not generated.",
            code="report_verification_failed",
            details={"errors": verification.get("errors") or []},
        )
    assert_json_safe(result)
    return json.dumps(result, ensure_ascii=False, allow_nan=False, indent=indent)


def build_markdown(result: dict[str, Any]) -> str:
    """Verify a research result and render a deterministic Markdown report."""
    verification = verify_result(result)
    if not verification.get("valid"):
        raise ReportVerificationError(
            "Research result failed deterministic verification; Markdown report was not generated.",
            code="report_verification_failed",
            details={"errors": verification.get("errors") or []},
        )
    if not isinstance(result, dict):
        raise ReportVerificationError("Research result must be an object.", code="invalid_result")

    evidence = _evidence_records(result)
    findings = _finding_records(result)
    sections: list[tuple[str, list[str]]] = []
    sections.append(("Executive Summary", _section_executive_summary(result)))
    sections.append(("Research Scope and Methodology", _section_scope(result)))
    overview = _section_company_overview(result)
    if overview:
        sections.append(("Company Overview", overview))
    calculation_section = _section_calculation_results(evidence)
    if calculation_section:
        sections.append(("Calculation Results", calculation_section))

    performance_records = _select_evidence(
        evidence,
        types=("financial_metric",),
        metrics_in={"revenue", "revenue_growth"},
    )
    performance_records.extend(
        _select_evidence(
            evidence,
            types=("financial_metric",),
            categories=("efficiency",),
        )
    )
    if performance_records:
        sections.append((
            "Financial Performance",
            _section_evidence_table(
                performance_records,
                intro=(
                    "Reported scale, growth and operating efficiency metrics normalized from the "
                    "supplied financial statements:"
                ),
            ),
        ))
    profitability_records = _select_evidence(
        evidence,
        types=("financial_metric",),
        categories=("profitability",),
        metrics_not_in={"revenue", "revenue_growth"},
    )
    if profitability_records:
        sections.append((
            "Profitability Analysis",
            _section_evidence_table(
                profitability_records,
                intro="Deterministic profitability ratios and returns from normalized reported figures:",
            ),
        ))
    liquidity_leverage_records = _select_evidence(
        evidence,
        types=("financial_metric",),
        categories=("liquidity", "leverage"),
    )
    if liquidity_leverage_records:
        sections.append((
            "Liquidity and Leverage Comparison" if any(
                f.get("type") == "comparison" for f in findings
            ) else "Liquidity and Leverage Analysis",
            _section_evidence_table(
                liquidity_leverage_records,
                intro="Deterministic liquidity and leverage ratios from normalized reported figures:",
            ),
        ))
    cash_flow_records = _select_evidence(
        evidence,
        types=("financial_metric",),
        categories=("cash_flow",),
    )
    if cash_flow_records:
        sections.append((
            "Cash Flow Analysis",
            _section_evidence_table(
                cash_flow_records,
                intro="Deterministic cash flow metrics from normalized reported figures:",
            ),
        ))
    valuation_records = _select_evidence(evidence, types=("valuation_metric",))
    if valuation_records:
        sections.append((
            "Valuation Analysis",
            _section_evidence_table(
                valuation_records,
                intro=(
                    "Valuation metrics use snapshot prices and shares with aligned reporting-period "
                    "statements; annual-period flow multiples only; currency conversions require explicit FX records:"
                ),
            ),
        ))
    historical_records = _select_evidence(
        evidence,
        types=("historical_performance_metric", "risk_metric"),
        company_required=True,
    )
    correlation_records = [
        e for e in evidence
        if e.get("type") == "risk_metric"
        and e.get("metric") == "correlation"
        and e.get("status") == "computed"
        and isinstance(e.get("pair"), list)
    ]
    if historical_records or correlation_records:
        hist_lines: list[str] = []
        if historical_records:
            hist_lines.extend([
                "Historical performance and risk metrics use local-currency prices on common observation dates "
                "(close prices by default; dividends excluded unless adjusted close was explicitly requested); "
                "no FX translation and no forward-filling:",
                "",
                *_evidence_table(historical_records),
            ])
        if correlation_records:
            if hist_lines:
                hist_lines.append("")
            hist_lines.append("Pairwise correlations on common return observation dates:")
            hist_lines.append("")
            hist_lines.append("| Pair | Correlation | Evidence |")
            hist_lines.append("| --- | --- | --- |")
            for record in correlation_records:
                pair = " / ".join(str(item) for item in (record.get("pair") or []))
                hist_lines.append(
                    "| " + " | ".join([
                        _cell(pair),
                        _cell(format_metric_value(record.get("value"), DISPLAY_NUMBER, "number")),
                        _cell(record.get("evidence_id")),
                    ]) + " |"
                )
        sections.append(("Historical Market Performance", hist_lines))
    comparative_lines = _section_comparative(result)
    if comparative_lines:
        sections.append(("Comparative Analysis", comparative_lines))
    strengths_lines = _section_relative(
        result,
        finding_type="relative_strength",
        intro=(
            "The following are factual relative financial advantages from reported metrics that pass "
            "conservative level checks. They are not absolute strength ratings or investment recommendations "
            "and may reflect business model, leverage, accounting measurement, scale or period effects. "
            "Ambiguous or negative-level metrics remain neutral comparisons in Comparative Analysis."
        ),
    )
    if strengths_lines:
        sections.append(("Relative Financial Advantages", strengths_lines))
    risks_lines = _section_relative(
        result,
        finding_type="risk_observation",
        intro=(
            "The following are factual relative financial-risk observations for metrics that cross a "
            "conservative risk threshold. They are not absolute risk ratings, a risk assessment or investment "
            "recommendations and may reflect business model, leverage, accounting measurement, scale or period "
            "effects. Ambiguous metrics remain neutral comparisons in Comparative Analysis."
        ),
    )
    if risks_lines:
        sections.append(("Relative Financial Risks", risks_lines))
    conclusion_lines = _section_conclusion(result)
    if conclusion_lines:
        sections.append(("Research Conclusion", conclusion_lines))
    sections.append(("Data Quality and Limitations", _section_data_quality(result)))
    sections.append(("Sources and Methodology", _section_sources(result)))

    output: list[str] = ["# Financial Research Report", ""]
    for index, (title, lines) in enumerate(sections, start=1):
        output.append(f"## {index}. {title}")
        output.append("")
        output.extend(lines)
        output.append("")
    output.extend([
        "---",
        "",
        "Generated deterministically from user-supplied data and the existing Financial Calculator, "
        "Financial Statement Analyzer and Stock Comparison Skills. No investment advice is provided.",
    ])
    return "\n".join(output).rstrip() + "\n"
