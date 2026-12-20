"""Evidence-based financial signals and anomaly detection.

Deterministic rules flag observable changes such as margin compression,
increasing leverage, deteriorating liquidity, negative operating cash flow,
divergence between net income and operating cash flow, unusual expense growth
and large working-capital shifts. Each observation reports factual evidence
and avoids unsupported claims about fraud, insolvency or misconduct. No
composite health score is produced.
"""
from __future__ import annotations

from typing import Any

from ..normalization import periods as periods_mod
from ..normalization.validator import get_value

_MARGIN_LABELS = {
    "gross_margin": "Gross margin",
    "operating_margin": "Operating margin",
    "net_margin": "Net profit margin",
}
_EXPENSE_LABELS = {
    "research_and_development_expenses": "Research and development expenses",
    "selling_and_marketing_expenses": "Selling and marketing expenses",
    "general_and_administrative_expenses": "General and administrative expenses",
    "selling_general_and_administrative_expenses": "Selling, general and administrative expenses",
    "operating_expenses": "Operating expenses",
}


def _pct(value: float, digits: int = 1) -> str:
    return f"{value * 100:.{digits}f}%"


def _ratio_value(ratios: dict[str, Any], period_id: str, category: str, name: str) -> float | None:
    entry = ratios.get(period_id, {}).get(category, {}).get(name)
    if entry and entry.get("status") == "computed":
        return entry.get("value")
    return None


def _growth_entry(trends: dict[str, Any], field: str, period_id: str) -> dict[str, Any] | None:
    for entry in trends.get("growth", {}).get(field, []):
        if entry.get("period") == period_id and entry.get("status") == "computed":
            return entry
    return None


def _amount(statements: dict[str, Any], statement_type: str, value: float) -> str:
    statement = statements.get(statement_type) or {}
    scale = statement.get("unit_scale") or 1.0
    unit = statement.get("reporting_unit") or "units"
    currency = statement.get("currency")
    prefix = f"{currency} " if currency else ""
    return f"{value / scale:,.0f} ({prefix}{unit})"


def _observation(
    code: str,
    direction: str,
    severity: str,
    category: str,
    period_id: str,
    prior_id: str | None,
    message: str,
    evidence: dict[str, Any],
    related_fields: list[str],
) -> dict[str, Any]:
    return {
        "code": code,
        "direction": direction,
        "severity": severity,
        "category": category,
        "period": period_id,
        "comparison_period": prior_id,
        "message": message,
        "evidence": evidence,
        "related_fields": related_fields,
    }


def detect_observations(
    statements: dict[str, Any],
    periods: list[dict[str, Any]],
    ratios: dict[str, Any],
    trends: dict[str, Any],
) -> list[dict[str, Any]]:
    chronological = sorted(periods, key=lambda p: (p.get("fiscal_year") or 0, p.get("period_type") or "", p["id"]))
    chrono_ids = [period["id"] for period in chronological]
    period_by_id = {period["id"]: period for period in periods}
    observations: list[dict[str, Any]] = []

    for index, period_id in enumerate(chrono_ids):
        prior_id = None
        if index > 0:
            candidate_id = chrono_ids[index - 1]
            current_period = period_by_id.get(period_id) or {"id": period_id}
            candidate_period = period_by_id.get(candidate_id) or {"id": candidate_id}
            if periods_mod.periods_comparable(current_period, candidate_period):
                prior_id = candidate_id

        net_income = get_value(statements, "income_statement", "net_income", period_id)
        revenue = get_value(statements, "income_statement", "revenue", period_id)
        total_equity = get_value(statements, "balance_sheet", "total_equity", period_id)
        ocf = get_value(statements, "cash_flow", "operating_cash_flow", period_id)
        fcf = _ratio_value(ratios, period_id, "cash_flow", "free_cash_flow")
        cash_conversion = _ratio_value(ratios, period_id, "cash_flow", "cash_conversion")

        # ---- Level-based signals -------------------------------------------------
        if net_income is not None and net_income < 0:
            observations.append(_observation(
                "net_loss", "negative", "watch", "profitability", period_id, prior_id,
                f"Net loss of {_amount(statements, 'income_statement', net_income)} was reported for {period_id}.",
                {"net_income": net_income}, ["net_income"],
            ))
        if total_equity is not None and total_equity < 0:
            observations.append(_observation(
                "negative_equity", "negative", "watch", "leverage", period_id, prior_id,
                f"Total equity was negative at {_amount(statements, 'balance_sheet', total_equity)} at the end of {period_id}.",
                {"total_equity": total_equity}, ["total_equity"],
            ))
        if ocf is not None:
            if ocf < 0:
                observations.append(_observation(
                    "negative_operating_cash_flow", "negative", "watch", "cash_flow", period_id, prior_id,
                    f"Operating cash flow was negative at {_amount(statements, 'cash_flow', ocf)} for {period_id}.",
                    {"operating_cash_flow": ocf}, ["operating_cash_flow"],
                ))
            else:
                observations.append(_observation(
                    "positive_operating_cash_flow", "positive", "info", "cash_flow", period_id, prior_id,
                    f"Operating cash flow was positive at {_amount(statements, 'cash_flow', ocf)} for {period_id}.",
                    {"operating_cash_flow": ocf}, ["operating_cash_flow"],
                ))
        if fcf is not None:
            if fcf < 0:
                observations.append(_observation(
                    "negative_free_cash_flow", "negative", "watch", "cash_flow", period_id, prior_id,
                    f"Free cash flow was negative at {_amount(statements, 'cash_flow', fcf)} for {period_id}.",
                    {"free_cash_flow": fcf}, ["operating_cash_flow", "capital_expenditure"],
                ))
            else:
                observations.append(_observation(
                    "positive_free_cash_flow", "positive", "info", "cash_flow", period_id, prior_id,
                    f"Free cash flow was positive at {_amount(statements, 'cash_flow', fcf)} for {period_id}.",
                    {"free_cash_flow": fcf}, ["operating_cash_flow", "capital_expenditure"],
                ))
        if net_income is not None and ocf is not None and net_income > 0 and ocf < 0:
            observations.append(_observation(
                "earnings_cash_divergence", "negative", "watch", "cash_flow", period_id, prior_id,
                f"{period_id} reported positive net income but negative operating cash flow, indicating a divergence between earnings and cash generation.",
                {"net_income": net_income, "operating_cash_flow": ocf}, ["net_income", "operating_cash_flow"],
            ))
        elif net_income is not None and net_income > 0 and cash_conversion is not None and 0 < cash_conversion < 0.7:
            observations.append(_observation(
                "weak_cash_conversion", "negative", "watch", "cash_flow", period_id, prior_id,
                f"Operating cash flow covered only {_pct(cash_conversion)} of net income in {period_id} (cash conversion below 70%).",
                {"net_income": net_income, "operating_cash_flow": ocf, "cash_conversion": cash_conversion},
                ["net_income", "operating_cash_flow"],
            ))
        coverage = _ratio_value(ratios, period_id, "solvency", "interest_coverage")
        if coverage is not None and coverage < 1.0:
            observations.append(_observation(
                "low_interest_coverage", "negative", "watch", "coverage", period_id, prior_id,
                f"Interest coverage was {coverage:.2f}x in {period_id}, below 1.0x (operating income does not cover reported interest expense).",
                {"interest_coverage": coverage, "operating_income": get_value(statements, "income_statement", "operating_income", period_id),
                 "interest_expense": get_value(statements, "income_statement", "interest_expense", period_id)},
                ["operating_income", "interest_expense"],
            ))

        if prior_id is None:
            continue

        # ---- Change-based signals ------------------------------------------------
        revenue_growth = _growth_entry(trends, "revenue", period_id)
        revenue_growth_rate = revenue_growth["growth_rate"] if revenue_growth else None
        if revenue_growth is not None:
            change = revenue_growth["growth_rate"]
            if change > 0:
                observations.append(_observation(
                    "revenue_growth", "positive", "info", "growth", period_id, prior_id,
                    f"Revenue grew {_pct(change)} year over year in {period_id}.",
                    {"growth_rate": change, "current_value": revenue_growth["current_value"], "prior_value": revenue_growth["prior_value"]},
                    ["revenue"],
                ))
            else:
                observations.append(_observation(
                    "revenue_decline", "negative", "watch", "growth", period_id, prior_id,
                    f"Revenue declined {_pct(abs(change))} year over year in {period_id}.",
                    {"growth_rate": change, "current_value": revenue_growth["current_value"], "prior_value": revenue_growth["prior_value"]},
                    ["revenue"],
                ))

        for ratio_name, label in _MARGIN_LABELS.items():
            entry = None
            for item in trends.get("margin_changes", {}).get(ratio_name, []):
                if item.get("period") == period_id and item.get("status") == "computed":
                    entry = item
                    break
            if entry is None:
                continue
            change_pp = entry["change_percentage_points"]
            current_value = entry["current_value"]
            if change_pp <= -1.0:
                observations.append(_observation(
                    "margin_compression", "negative", "watch", "profitability", period_id, prior_id,
                    f"{label} declined {abs(change_pp):.1f} percentage points year over year to {_pct(current_value)} in {period_id}.",
                    {"change_percentage_points": change_pp, "current_value": current_value, "prior_value": entry["prior_value"]},
                    [ratio_name],
                ))
            elif change_pp >= 1.0:
                # A widening margin is only a strength when the margin is positive;
                # a smaller loss margin is reported as a neutral factual signal.
                positive = current_value > 0
                verb = "improved" if positive else "increased"
                observations.append(_observation(
                    "margin_expansion", "positive" if positive else "neutral", "info", "profitability", period_id, prior_id,
                    f"{label} {verb} {change_pp:.1f} percentage points year over year to {_pct(current_value)} in {period_id}.",
                    {"change_percentage_points": change_pp, "current_value": current_value, "prior_value": entry["prior_value"]},
                    [ratio_name],
                ))

        # Leverage: debt-to-assets relative and absolute increase
        d2a_current = _ratio_value(ratios, period_id, "solvency", "debt_to_assets")
        d2a_prior = _ratio_value(ratios, prior_id, "solvency", "debt_to_assets")
        if d2a_current is not None and d2a_prior is not None and d2a_prior > 0:
            relative = (d2a_current - d2a_prior) / d2a_prior
            absolute = d2a_current - d2a_prior
            total_debt_now = get_value(statements, "balance_sheet", "total_debt", period_id)
            total_debt_prior = get_value(statements, "balance_sheet", "total_debt", prior_id)
            if relative >= 0.20 and absolute >= 0.02:
                observations.append(_observation(
                    "leverage_increase", "negative", "watch", "leverage", period_id, prior_id,
                    f"Debt-to-assets increased from {d2a_prior:.3f} to {d2a_current:.3f} ({_pct(relative)} relative change) in {period_id}, "
                    f"with total debt moving from {_amount(statements, 'balance_sheet', total_debt_prior)} to {_amount(statements, 'balance_sheet', total_debt_now)}.",
                    {"debt_to_assets_current": d2a_current, "debt_to_assets_prior": d2a_prior, "relative_change": relative,
                     "total_debt_current": total_debt_now, "total_debt_prior": total_debt_prior},
                    ["total_debt", "debt_to_assets"],
                ))
            elif relative <= -0.20 and absolute <= -0.02:
                observations.append(_observation(
                    "leverage_reduction", "positive", "info", "leverage", period_id, prior_id,
                    f"Debt-to-assets decreased from {d2a_prior:.3f} to {d2a_current:.3f} ({_pct(relative)} relative change) in {period_id}.",
                    {"debt_to_assets_current": d2a_current, "debt_to_assets_prior": d2a_prior, "relative_change": relative},
                    ["total_debt", "debt_to_assets"],
                ))

        # Liquidity
        current_ratio_now = _ratio_value(ratios, period_id, "liquidity", "current_ratio")
        current_ratio_prior = _ratio_value(ratios, prior_id, "liquidity", "current_ratio")
        if current_ratio_now is not None and current_ratio_prior is not None and current_ratio_prior > 0:
            relative = (current_ratio_now - current_ratio_prior) / current_ratio_prior
            if relative <= -0.15:
                observations.append(_observation(
                    "liquidity_deterioration", "negative", "watch", "liquidity", period_id, prior_id,
                    f"Current ratio declined from {current_ratio_prior:.2f}x to {current_ratio_now:.2f}x ({_pct(relative)} change) in {period_id}.",
                    {"current_ratio_current": current_ratio_now, "current_ratio_prior": current_ratio_prior, "relative_change": relative},
                    ["current_ratio", "current_assets", "current_liabilities"],
                ))
            elif relative >= 0.15:
                observations.append(_observation(
                    "liquidity_improvement", "positive", "info", "liquidity", period_id, prior_id,
                    f"Current ratio improved from {current_ratio_prior:.2f}x to {current_ratio_now:.2f}x ({_pct(relative)} change) in {period_id}.",
                    {"current_ratio_current": current_ratio_now, "current_ratio_prior": current_ratio_prior, "relative_change": relative},
                    ["current_ratio", "current_assets", "current_liabilities"],
                ))

        # Unusual expense growth
        for field, label in _EXPENSE_LABELS.items():
            entry = _growth_entry(trends, field, period_id)
            if entry is None:
                continue
            growth_rate = entry["growth_rate"]
            threshold = 0.20 if revenue_growth_rate is None else max(0.20, 2.0 * revenue_growth_rate)
            if growth_rate > threshold:
                comparison = _pct(revenue_growth_rate) if revenue_growth_rate is not None else "not available"
                observations.append(_observation(
                    "expense_growth_outpaces_revenue", "watch", "watch", "profitability", period_id, prior_id,
                    f"{label} grew {_pct(growth_rate)} year over year in {period_id}, outpacing revenue growth ({comparison}).",
                    {"expense_growth_rate": growth_rate, "revenue_growth_rate": revenue_growth_rate, "threshold": threshold,
                     "current_value": entry["current_value"], "prior_value": entry["prior_value"]},
                    [field, "revenue"],
                ))

        # Working-capital shifts
        for field, label in (("accounts_receivable", "Accounts receivable"), ("inventory", "Inventory")):
            entry = _growth_entry(trends, field, period_id)
            if entry is None or revenue is None or revenue <= 0:
                continue
            growth_rate = entry["growth_rate"]
            delta = entry["absolute_change"]
            if abs(growth_rate) >= 0.25 and abs(delta) >= 0.05 * revenue:
                word = "increased" if delta > 0 else "decreased"
                observations.append(_observation(
                    "working_capital_shift", "watch" if delta > 0 else "neutral", "info", "working_capital", period_id, prior_id,
                    f"{label} {word} {_pct(abs(growth_rate))} year over year in {period_id}; the change equals {abs(delta) / revenue * 100:.1f}% of {period_id} revenue.",
                    {"growth_rate": growth_rate, "change": delta, "revenue": revenue,
                     "current_value": entry["current_value"], "prior_value": entry["prior_value"]},
                    [field, "revenue"],
                ))

    order = {pid: idx for idx, pid in enumerate(chrono_ids)}
    observations.sort(key=lambda item: (order.get(item["period"], 0), item["code"]))
    return observations
