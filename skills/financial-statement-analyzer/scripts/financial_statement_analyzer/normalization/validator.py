"""Deterministic validation of normalized financial statements.

Checks are evidence-based and never modify extracted values. Each check
returns a structured record with status ``pass``, ``fail``, ``warning`` or
``skipped`` plus the inputs, difference and tolerance used. Tolerances account
for rounding in the reported unit (2 reporting units or 0.1% of the largest
amount, whichever is larger).
"""
from __future__ import annotations

from typing import Any

from ..models import STATEMENT_TYPES
from .field_mapping import SPECS_BY_STATEMENT


def get_value(statements: dict[str, Any], statement_type: str, field: str, period_id: str) -> float | None:
    statement = statements.get(statement_type)
    if not statement or not statement.get("located"):
        return None
    field_entry = statement.get("fields", {}).get(field)
    if not field_entry:
        return None
    return field_entry.get("values", {}).get(period_id)


def compute_tolerance(*values: float | None, unit_scale: float = 1.0) -> float:
    magnitude = max((abs(value) for value in values if value is not None), default=0.0)
    return max(2.0 * unit_scale, 0.001 * magnitude)


def _check(
    check: str,
    statement: str,
    period: str | None,
    status: str,
    message: str,
    **extra: Any,
) -> dict[str, Any]:
    record = {"check": check, "statement": statement, "period": period, "status": status, "message": message}
    record.update(extra)
    return record


def _balance_sheet_identity(statements: dict[str, Any], periods: list[dict[str, Any]]) -> list[dict[str, Any]]:
    checks = []
    bs = statements.get("balance_sheet")
    if not bs or not bs.get("located"):
        return [_check("balance_sheet_identity", "balance_sheet", None, "skipped", "Balance sheet was not located.")]
    unit_scale = bs.get("unit_scale", 1.0)
    for period in periods:
        pid = period["id"]
        assets = get_value(statements, "balance_sheet", "total_assets", pid)
        liabilities = get_value(statements, "balance_sheet", "total_liabilities", pid)
        equity = get_value(statements, "balance_sheet", "total_equity", pid)
        missing = [name for name, value in (("total_assets", assets), ("total_liabilities", liabilities), ("total_equity", equity)) if value is None]
        if missing:
            checks.append(_check(
                "balance_sheet_identity", "balance_sheet", pid, "skipped",
                f"Cannot verify Total assets = Total liabilities + Total equity; missing: {', '.join(missing)}.",
                missing_fields=missing,
            ))
            continue
        difference = assets - (liabilities + equity)
        tolerance = compute_tolerance(assets, liabilities, equity, unit_scale=unit_scale)
        passed = abs(difference) <= tolerance
        checks.append(_check(
            "balance_sheet_identity", "balance_sheet", pid, "pass" if passed else "fail",
            (
                f"Total assets ({assets:,.0f}) equal Total liabilities ({liabilities:,.0f}) + Total equity ({equity:,.0f}); "
                f"difference {difference:,.0f} within tolerance {tolerance:,.0f}."
                if passed
                else f"Balance sheet identity failed: Total assets ({assets:,.0f}) vs Total liabilities + Total equity "
                     f"({liabilities + equity:,.0f}); difference {difference:,.0f} exceeds tolerance {tolerance:,.0f}."
            ),
            inputs={"total_assets": assets, "total_liabilities": liabilities, "total_equity": equity},
            difference=difference,
            tolerance=tolerance,
        ))
    return checks


def _gross_profit_identity(statements: dict[str, Any], periods: list[dict[str, Any]]) -> list[dict[str, Any]]:
    checks = []
    income = statements.get("income_statement")
    if not income or not income.get("located"):
        return [_check("gross_profit_identity", "income_statement", None, "skipped", "Income statement was not located.")]
    unit_scale = income.get("unit_scale", 1.0)
    gross_entry = income.get("fields", {}).get("gross_profit")
    for period in periods:
        pid = period["id"]
        revenue = get_value(statements, "income_statement", "revenue", pid)
        cost = get_value(statements, "income_statement", "cost_of_revenue", pid)
        gross = get_value(statements, "income_statement", "gross_profit", pid)
        missing = [name for name, value in (("revenue", revenue), ("cost_of_revenue", cost), ("gross_profit", gross)) if value is None]
        if missing:
            checks.append(_check(
                "gross_profit_identity", "income_statement", pid, "skipped",
                f"Cannot verify Gross profit = Revenue - Cost of revenue; missing: {', '.join(missing)}.",
                missing_fields=missing,
            ))
            continue
        expected = revenue - cost
        difference = gross - expected
        tolerance = compute_tolerance(revenue, cost, gross, unit_scale=unit_scale)
        passed = abs(difference) <= tolerance
        derived = bool(gross_entry and gross_entry.get("status") == "derived")
        message = (
            f"Gross profit ({gross:,.0f}) equals Revenue ({revenue:,.0f}) - Cost of revenue ({cost:,.0f}); "
            f"difference {difference:,.0f} within tolerance {tolerance:,.0f}."
            if passed
            else f"Gross profit identity failed: reported gross profit ({gross:,.0f}) vs Revenue - Cost of revenue "
                 f"({expected:,.0f}); difference {difference:,.0f} exceeds tolerance {tolerance:,.0f}."
        )
        if derived:
            message += " Gross profit is a derived field computed from this identity."
        checks.append(_check(
            "gross_profit_identity", "income_statement", pid, "pass" if passed else "fail", message,
            inputs={"revenue": revenue, "cost_of_revenue": cost, "gross_profit": gross},
            difference=difference,
            tolerance=tolerance,
            derived_target=derived,
        ))
    return checks


def _cash_flow_reconciliation(statements: dict[str, Any], periods: list[dict[str, Any]]) -> list[dict[str, Any]]:
    checks = []
    cash = statements.get("cash_flow")
    if not cash or not cash.get("located"):
        return [_check("cash_flow_reconciliation", "cash_flow", None, "skipped", "Cash flow statement was not located.")]
    unit_scale = cash.get("unit_scale", 1.0)
    for period in periods:
        pid = period["id"]
        cfo = get_value(statements, "cash_flow", "operating_cash_flow", pid)
        cfi = get_value(statements, "cash_flow", "investing_cash_flow", pid)
        cff = get_value(statements, "cash_flow", "financing_cash_flow", pid)
        net_change = get_value(statements, "cash_flow", "net_change_in_cash", pid)
        fx = get_value(statements, "cash_flow", "effect_of_exchange_rate_on_cash", pid)
        missing = [name for name, value in (
            ("operating_cash_flow", cfo), ("investing_cash_flow", cfi), ("financing_cash_flow", cff), ("net_change_in_cash", net_change)
        ) if value is None]
        if missing:
            checks.append(_check(
                "cash_flow_reconciliation", "cash_flow", pid, "skipped",
                f"Cannot verify cash flow reconciliation; missing: {', '.join(missing)}.",
                missing_fields=missing,
            ))
            continue
        core = cfo + cfi + cff
        tolerance = compute_tolerance(cfo, cfi, cff, net_change, fx, unit_scale=unit_scale)
        difference_without_fx = net_change - core
        difference_with_fx = (net_change - (core + fx)) if fx is not None else None
        passed_without = abs(difference_without_fx) <= tolerance
        passed_with = difference_with_fx is not None and abs(difference_with_fx) <= tolerance
        passed = passed_without or passed_with
        fx_included = bool(passed_with and not passed_without)
        if passed_without:
            difference = difference_without_fx
            detail = "net change equals CFO + CFI + CFF (FX effect reported separately or nil)."
        elif passed_with:
            difference = difference_with_fx
            detail = "net change equals CFO + CFI + CFF + FX effect."
        else:
            difference = difference_with_fx if (difference_with_fx is not None and abs(difference_with_fx) < abs(difference_without_fx)) else difference_without_fx
            detail = "net change does not reconcile with CFO + CFI + CFF (with or without FX effect)."
        checks.append(_check(
            "cash_flow_reconciliation", "cash_flow", pid, "pass" if passed else "fail",
            f"CFO ({cfo:,.0f}) + CFI ({cfi:,.0f}) + CFF ({cff:,.0f}) vs net change in cash ({net_change:,.0f}): {detail}",
            inputs={
                "operating_cash_flow": cfo, "investing_cash_flow": cfi, "financing_cash_flow": cff,
                "net_change_in_cash": net_change, "effect_of_exchange_rate_on_cash": fx,
            },
            difference=difference,
            difference_without_fx=difference_without_fx,
            difference_with_fx=difference_with_fx,
            tolerance=tolerance,
            fx_included_in_match=fx_included,
        ))
    return checks


def _cash_rollforward(statements: dict[str, Any], periods: list[dict[str, Any]]) -> list[dict[str, Any]]:
    checks = []
    cash = statements.get("cash_flow")
    if not cash or not cash.get("located"):
        return []
    unit_scale = cash.get("unit_scale", 1.0)
    for period in periods:
        pid = period["id"]
        beginning = get_value(statements, "cash_flow", "cash_beginning_of_period", pid)
        ending = get_value(statements, "cash_flow", "cash_end_of_period", pid)
        net_change = get_value(statements, "cash_flow", "net_change_in_cash", pid)
        fx = get_value(statements, "cash_flow", "effect_of_exchange_rate_on_cash", pid)
        if beginning is None or ending is None or net_change is None:
            checks.append(_check(
                "cash_rollforward", "cash_flow", pid, "skipped",
                "Cannot verify beginning + net change = ending cash; beginning, ending or net change is unavailable.",
            ))
            continue
        tolerance = compute_tolerance(beginning, ending, net_change, fx, unit_scale=unit_scale)
        diff_plain = ending - (beginning + net_change)
        diff_fx = (ending - (beginning + net_change + fx)) if fx is not None else None
        passed_plain = abs(diff_plain) <= tolerance
        passed_fx = diff_fx is not None and abs(diff_fx) <= tolerance
        passed = passed_plain or passed_fx
        if passed_plain:
            difference = diff_plain
            detail = "FX effect is included in net change (or nil)."
        elif passed_fx:
            difference = diff_fx
            detail = "FX effect is added separately to net change."
        else:
            difference = diff_fx if (diff_fx is not None and abs(diff_fx) < abs(diff_plain)) else diff_plain
            detail = "beginning cash + net change (+ FX) does not equal ending cash."
        checks.append(_check(
            "cash_rollforward", "cash_flow", pid, "pass" if passed else "fail",
            f"Beginning cash ({beginning:,.0f}) + net change ({net_change:,.0f}) vs ending cash ({ending:,.0f}): {detail}",
            inputs={
                "cash_beginning_of_period": beginning, "cash_end_of_period": ending,
                "net_change_in_cash": net_change, "effect_of_exchange_rate_on_cash": fx,
            },
            difference=difference,
            tolerance=tolerance,
        ))
    return checks


def _document_consistency(statements: dict[str, Any], document_periods: list[dict[str, Any]]) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    located = {stype: statements[stype] for stype in STATEMENT_TYPES if stype in statements and statements[stype].get("located")}
    missing_statements = [stype for stype in STATEMENT_TYPES if stype not in located]

    if not missing_statements:
        checks.append(_check("statement_coverage", "all", None, "pass", "Income statement, balance sheet and cash flow statement were all located."))
    else:
        checks.append(_check(
            "statement_coverage", "all", None, "warning",
            f"Primary statement(s) not located: {', '.join(missing_statements)}. Related ratios and checks are skipped.",
            missing_statements=missing_statements,
        ))

    currencies = {stype: stmt.get("currency") for stype, stmt in located.items() if stmt.get("currency")}
    if not currencies:
        checks.append(_check("currency_consistency", "all", None, "skipped", "No reporting currency was detected in any located statement."))
    elif len(set(currencies.values())) == 1:
        currency = next(iter(currencies.values()))
        checks.append(_check("currency_consistency", "all", None, "pass", f"All located statements report in {currency}.", currency=currency))
    else:
        checks.append(_check(
            "currency_consistency", "all", None, "fail",
            f"Statements report different currencies: {currencies}. Values are not converted between currencies.",
            currencies=currencies,
        ))

    units = {stype: stmt.get("unit_scale") for stype, stmt in located.items()}
    if len(set(units.values())) > 1:
        checks.append(_check(
            "unit_consistency", "all", None, "warning",
            f"Statements were reported in different units: {units}. Each statement keeps its own unit scale; ratios use normalized currency units.",
            unit_scales=units,
        ))
    elif units:
        scale = next(iter(units.values()))
        checks.append(_check("unit_consistency", "all", None, "pass", f"All located statements use the same reporting unit scale ({scale:g}).", unit_scale=scale))

    undetected = [stype for stype, stmt in located.items() if not stmt.get("unit_evidence")]
    if undetected:
        checks.append(_check(
            "unit_detection", "all", None, "warning",
            f"Reporting unit was not explicitly detected for: {', '.join(undetected)}; values were kept in 'units'.",
        ))
    elif located:
        checks.append(_check("unit_detection", "all", None, "pass", "Reporting unit was explicitly detected for every located statement."))

    document_ids = [period["id"] for period in document_periods]
    mismatches = {}
    for stype, stmt in located.items():
        if list(stmt.get("periods", [])) != document_ids:
            mismatches[stype] = stmt.get("periods", [])
    if mismatches:
        checks.append(_check(
            "period_alignment", "all", None, "warning",
            f"Reporting periods differ across statements: document periods {document_ids}; by statement {mismatches}. Only matching period identifiers are compared.",
            mismatches=mismatches,
        ))
    elif located:
        checks.append(_check("period_alignment", "all", None, "pass", f"All statements cover the same reporting periods: {document_ids}."))
    return checks


def validate(
    statements: dict[str, Any],
    periods: list[dict[str, Any]],
) -> dict[str, Any]:
    """Run all validation checks and return checks plus a status summary."""
    checks: list[dict[str, Any]] = []
    checks.extend(_balance_sheet_identity(statements, periods))
    checks.extend(_gross_profit_identity(statements, periods))
    checks.extend(_cash_flow_reconciliation(statements, periods))
    checks.extend(_cash_rollforward(statements, periods))
    checks.extend(_document_consistency(statements, periods))

    summary = {"pass": 0, "fail": 0, "warning": 0, "skipped": 0, "total": len(checks)}
    for check in checks:
        status = check["status"]
        summary[status] = summary.get(status, 0) + 1
    return {"checks": checks, "summary": summary}


def collect_missing_data(statements: dict[str, Any], document_periods: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """List canonical fields/periods with no extracted value."""
    missing: list[dict[str, Any]] = []
    document_ids = [period["id"] for period in document_periods]
    for statement_type in STATEMENT_TYPES:
        statement = statements.get(statement_type)
        if not statement or not statement.get("located"):
            missing.append({
                "statement": statement_type,
                "field": None,
                "period": None,
                "reason": "statement not located in the document",
            })
            continue
        period_ids = statement.get("periods") or document_ids
        fields = statement.get("fields", {})
        for spec in SPECS_BY_STATEMENT[statement_type]:
            entry = fields.get(spec.name)
            if entry is None:
                for pid in period_ids:
                    missing.append({
                        "statement": statement_type,
                        "field": spec.name,
                        "period": pid,
                        "reason": "field not reported or not mapped in the located statement",
                    })
                continue
            for pid in period_ids:
                if pid not in entry.get("values", {}):
                    missing.append({
                        "statement": statement_type,
                        "field": spec.name,
                        "period": pid,
                        "reason": "no value for this period in the extracted rows",
                    })

        # Derived-only fields are not part of FIELD_SPECS; list them when their
        # underlying inputs make the derived metric unavailable.
        if statement_type == "balance_sheet" and "total_debt" not in fields:
            has_component = bool(fields.get("short_term_debt") or fields.get("long_term_debt"))
            reason = (
                "derived field not computed for the provided statement data"
                if has_component else
                "derived field unavailable: no reported short-term or long-term debt components"
            )
            for pid in period_ids:
                missing.append({
                    "statement": statement_type,
                    "field": "total_debt",
                    "period": pid,
                    "reason": reason,
                })
        if statement_type == "cash_flow":
            for pid in period_ids:
                ocf = get_value(statements, "cash_flow", "operating_cash_flow", pid)
                capex = get_value(statements, "cash_flow", "capital_expenditure", pid)
                if ocf is None or capex is None:
                    missing_inputs = [
                        name for name, value in (("operating_cash_flow", ocf), ("capital_expenditure", capex))
                        if value is None
                    ]
                    missing.append({
                        "statement": statement_type,
                        "field": "free_cash_flow",
                        "period": pid,
                        "reason": f"derived field unavailable: missing {', '.join(missing_inputs)}",
                    })
    return missing
