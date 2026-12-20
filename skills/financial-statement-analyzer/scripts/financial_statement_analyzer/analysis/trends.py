"""Historical trend analysis: YoY growth, margin changes, common-size, horizontal
analysis, CAGR and DuPont decomposition over comparable periods.

Rules:
- Growth rates are only reported for consecutive fiscal years of the same
  period type (``periods_comparable(current, prior)``). Mixed period types and
  multi-year gaps are returned as ``not_comparable`` and never described as
  year-over-year changes.
- Growth rates are only reported when the prior-period base is strictly
  positive. A zero base is "not_meaningful" (undefined); a negative base is
  "not_meaningful" (the percentage change would be misleading), while the
  absolute change is still reported.
- Margin changes are percentage-point differences (decimal change x 100),
  never percent changes.
- Periods of different types are not compared in horizontal or CAGR analysis.
"""
from __future__ import annotations

from typing import Any

from ..normalization import periods as periods_mod
from ..normalization.validator import get_value

GROWTH_FIELDS: tuple[tuple[str, str], ...] = (
    ("income_statement", "revenue"),
    ("income_statement", "gross_profit"),
    ("income_statement", "operating_income"),
    ("income_statement", "net_income"),
    ("income_statement", "cost_of_revenue"),
    ("income_statement", "research_and_development_expenses"),
    ("income_statement", "selling_and_marketing_expenses"),
    ("income_statement", "general_and_administrative_expenses"),
    ("income_statement", "selling_general_and_administrative_expenses"),
    ("income_statement", "operating_expenses"),
    ("income_statement", "interest_expense"),
    ("balance_sheet", "total_assets"),
    ("balance_sheet", "total_equity"),
    ("balance_sheet", "total_debt"),
    ("balance_sheet", "cash_and_cash_equivalents"),
    ("balance_sheet", "accounts_receivable"),
    ("balance_sheet", "inventory"),
    ("balance_sheet", "current_assets"),
    ("balance_sheet", "current_liabilities"),
    ("balance_sheet", "accounts_payable"),
    ("cash_flow", "operating_cash_flow"),
    ("cash_flow", "capital_expenditure"),
    ("cash_flow", "dividends_paid"),
    ("cash_flow", "share_repurchases"),
    ("cash_flow", "depreciation_and_amortization"),
    ("cash_flow", "free_cash_flow"),
)

HORIZONTAL_FIELDS: tuple[tuple[str, str], ...] = (
    ("income_statement", "revenue"),
    ("income_statement", "gross_profit"),
    ("income_statement", "operating_income"),
    ("income_statement", "net_income"),
    ("balance_sheet", "total_assets"),
    ("balance_sheet", "total_equity"),
    ("cash_flow", "operating_cash_flow"),
    ("cash_flow", "free_cash_flow"),
)

MARGIN_RATIOS = ("gross_margin", "operating_margin", "net_margin", "roa", "roe")

INCOME_COMMON_FIELDS = (
    "revenue", "cost_of_revenue", "gross_profit", "research_and_development_expenses",
    "selling_and_marketing_expenses", "general_and_administrative_expenses",
    "selling_general_and_administrative_expenses", "operating_expenses", "operating_income",
    "interest_expense", "income_before_tax", "income_tax_expense", "net_income",
)

BALANCE_COMMON_FIELDS = (
    "cash_and_cash_equivalents", "short_term_investments", "accounts_receivable", "inventory",
    "current_assets", "total_assets", "accounts_payable", "short_term_debt", "long_term_debt",
    "total_debt", "current_liabilities", "total_liabilities", "total_equity",
)


def _value_for(statements: dict[str, Any], ratios: dict[str, Any], statement_type: str, field: str, period_id: str) -> float | None:
    if field == "free_cash_flow":
        entry = ratios.get(period_id, {}).get("cash_flow", {}).get("free_cash_flow")
        if entry and entry.get("status") == "computed":
            return entry["value"]
        return None
    return get_value(statements, statement_type, field, period_id)


def _growth_entry(
    current: float | None,
    prior: float | None,
    period_id: str,
    prior_id: str,
    not_comparable_reason: str | None = None,
) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "period": period_id,
        "prior_period": prior_id,
        "status": "unavailable",
        "current_value": current,
        "prior_value": prior,
        "absolute_change": None,
        "growth_rate": None,
        "reason": None,
    }
    if not_comparable_reason:
        entry["status"] = "not_comparable"
        entry["reason"] = not_comparable_reason
        return entry
    if current is None or prior is None:
        missing = []
        if current is None:
            missing.append(period_id)
        if prior is None:
            missing.append(prior_id)
        entry["reason"] = f"Missing value for period(s): {', '.join(missing)}"
        return entry
    entry["absolute_change"] = current - prior
    if prior > 0:
        entry["status"] = "computed"
        entry["growth_rate"] = (current - prior) / prior
    elif prior == 0:
        entry["status"] = "not_meaningful"
        entry["reason"] = "Prior-period value is zero; percentage growth is undefined."
    else:
        entry["status"] = "not_meaningful"
        entry["reason"] = "Prior-period value is negative; percentage growth is not meaningful (absolute change is reported)."
    return entry


def compute_trends(
    statements: dict[str, Any],
    periods: list[dict[str, Any]],
    ratios: dict[str, Any],
) -> dict[str, Any]:
    """Compute trend tables across the document's periods."""
    chronological = sorted(periods, key=lambda p: (p.get("fiscal_year") or 0, p.get("period_type") or "", p["id"]))
    chrono_ids = [period["id"] for period in chronological]
    period_by_id = {period["id"]: period for period in periods}
    mixed_period_types = len({period.get("period_type") for period in periods if period.get("fiscal_year") is not None}) > 1

    def _comparison_reason(period_id: str, prior_id: str) -> str | None:
        current_period = period_by_id.get(period_id) or {"id": period_id}
        prior_period = period_by_id.get(prior_id) or {"id": prior_id}
        if periods_mod.periods_comparable(current_period, prior_period):
            return None
        current_year = current_period.get("fiscal_year")
        prior_year = prior_period.get("fiscal_year")
        current_type = current_period.get("period_type")
        prior_type = prior_period.get("period_type")
        if current_type != prior_type:
            return (
                f"Not comparable: period types differ ({prior_id} is {prior_type}; {period_id} is {current_type}); "
                "cross-period-type comparisons are not reported."
            )
        if isinstance(current_year, int) and isinstance(prior_year, int) and current_year - prior_year != 1:
            return (
                f"Not comparable: fiscal years are not consecutive ({prior_id} to {period_id} spans "
                f"{current_year - prior_year} years); multi-year changes are not year-over-year growth."
            )
        return f"Not comparable: {prior_id} is not the immediately preceding fiscal year of the same period type as {period_id}."

    # Year-over-year growth across comparable adjacent chronological periods
    growth: dict[str, list[dict[str, Any]]] = {}
    for statement_type, field in GROWTH_FIELDS:
        entries = []
        for index in range(1, len(chrono_ids)):
            prior_id, period_id = chrono_ids[index - 1], chrono_ids[index]
            current_value = _value_for(statements, ratios, statement_type, field, period_id)
            prior_value = _value_for(statements, ratios, statement_type, field, prior_id)
            entries.append(_growth_entry(
                current_value, prior_value, period_id, prior_id,
                not_comparable_reason=_comparison_reason(period_id, prior_id),
            ))
        growth[field] = entries

    # Margin changes in percentage points (comparable periods only)
    margin_changes: dict[str, list[dict[str, Any]]] = {}
    for ratio_name in MARGIN_RATIOS:
        entries = []
        for index in range(1, len(chrono_ids)):
            prior_id, period_id = chrono_ids[index - 1], chrono_ids[index]
            current_entry = ratios.get(period_id, {}).get("profitability", {}).get(ratio_name, {})
            prior_entry = ratios.get(prior_id, {}).get("profitability", {}).get(ratio_name, {})
            comparison_reason = _comparison_reason(period_id, prior_id)
            entry: dict[str, Any] = {
                "period": period_id,
                "prior_period": prior_id,
                "status": "unavailable",
                "current_value": current_entry.get("value"),
                "prior_value": prior_entry.get("value"),
                "change_decimal": None,
                "change_percentage_points": None,
                "direction": None,
                "reason": None,
            }
            if comparison_reason:
                entry["status"] = "not_comparable"
                entry["reason"] = comparison_reason
            elif current_entry.get("status") != "computed" or prior_entry.get("status") != "computed":
                reasons = []
                if current_entry.get("status") != "computed":
                    reasons.append(f"{period_id}: {current_entry.get('reason') or 'not computed'}")
                if prior_entry.get("status") != "computed":
                    reasons.append(f"{prior_id}: {prior_entry.get('reason') or 'not computed'}")
                entry["reason"] = "; ".join(reasons)
            else:
                change = current_entry["value"] - prior_entry["value"]
                entry["status"] = "computed"
                entry["change_decimal"] = change
                entry["change_percentage_points"] = change * 100.0
                entry["direction"] = "improved" if change > 0 else ("deteriorated" if change < 0 else "unchanged")
            entries.append(entry)
        margin_changes[ratio_name] = entries

    # Common-size analysis
    common_size: dict[str, Any] = {}
    for period in periods:
        pid = period["id"]
        income_base = get_value(statements, "income_statement", "revenue", pid)
        income_section: dict[str, Any] = {
            "base_field": "revenue",
            "base_value": income_base,
            "status": "computed" if (income_base is not None and income_base > 0) else "skipped",
            "reason": None,
            "ratios": {},
        }
        if income_section["status"] == "skipped":
            income_section["reason"] = "Revenue is unavailable or non-positive; common-size income statement ratios are undefined."
        for field in INCOME_COMMON_FIELDS:
            value = get_value(statements, "income_statement", field, pid)
            income_section["ratios"][field] = (value / income_base) if (value is not None and income_base is not None and income_base > 0) else None

        asset_base = get_value(statements, "balance_sheet", "total_assets", pid)
        balance_section: dict[str, Any] = {
            "base_field": "total_assets",
            "base_value": asset_base,
            "status": "computed" if (asset_base is not None and asset_base > 0) else "skipped",
            "reason": None,
            "ratios": {},
        }
        if balance_section["status"] == "skipped":
            balance_section["reason"] = "Total assets is unavailable or non-positive; common-size balance sheet ratios are undefined."
        for field in BALANCE_COMMON_FIELDS:
            value = get_value(statements, "balance_sheet", field, pid)
            balance_section["ratios"][field] = (value / asset_base) if (value is not None and asset_base is not None and asset_base > 0) else None
        common_size[pid] = {"income_statement": income_section, "balance_sheet": balance_section}

    # Horizontal analysis (index base = 100 at earliest period with a value)
    horizontal: dict[str, Any] = {}
    for statement_type, field in HORIZONTAL_FIELDS:
        values = [(pid, _value_for(statements, ratios, statement_type, field, pid)) for pid in chrono_ids]
        with_values = [(pid, value) for pid, value in values if value is not None]
        entry = {"base_period": None, "base_value": None, "status": "skipped", "reason": None, "indexes": {}}
        if mixed_period_types:
            entry["reason"] = "Cannot build a horizontal index across mixed period types (annual, half-year, quarterly)."
        elif not with_values:
            entry["reason"] = "No values available for this field."
        else:
            base_pid, base_value = with_values[0]
            entry["base_period"] = base_pid
            entry["base_value"] = base_value
            if base_value <= 0:
                entry["reason"] = "Base-period value is zero or negative; a horizontal index is not meaningful."
                for pid, _value in values:
                    entry["indexes"][pid] = None
            else:
                entry["status"] = "computed"
                for pid, value in values:
                    entry["indexes"][pid] = (value / base_value * 100.0) if value is not None else None
        horizontal[field] = entry

    # Compound annual growth rate
    cagr: dict[str, Any] = {}
    for statement_type, field in HORIZONTAL_FIELDS:
        values = [(pid, _value_for(statements, ratios, statement_type, field, pid)) for pid in chrono_ids]
        with_values = [(pid, value) for pid, value in values if value is not None]
        entry = {"status": "skipped", "value": None, "start_period": None, "end_period": None, "years": None, "reason": None}
        if mixed_period_types:
            entry["reason"] = "Cannot compute CAGR across mixed period types (annual, half-year, quarterly)."
        elif len(with_values) < 2:
            entry["reason"] = "At least two periods with values are required for CAGR."
        else:
            (start_pid, start_value), (end_pid, end_value) = with_values[0], with_values[-1]
            start_year = period_by_id[start_pid].get("fiscal_year")
            end_year = period_by_id[end_pid].get("fiscal_year")
            years = (end_year - start_year) if (start_year is not None and end_year is not None) else None
            entry.update({"start_period": start_pid, "end_period": end_pid, "years": years})
            if not years or years <= 0:
                entry["reason"] = "Period years are unavailable or not increasing."
            elif start_value <= 0 or end_value <= 0:
                entry["reason"] = "CAGR requires positive start and end values; negative or zero values make it not meaningful."
            else:
                entry["status"] = "computed"
                entry["value"] = (end_value / start_value) ** (1.0 / years) - 1.0
        cagr[field] = entry

    # DuPont decomposition over periods
    dupont: dict[str, Any] = {}
    for period in periods:
        pid = period["id"]
        entry = ratios.get(pid, {}).get("profitability", {}).get("dupont", {})
        summary = {
            "status": entry.get("status", "skipped"),
            "value": entry.get("value"),
            "reason": entry.get("reason"),
            "convention": entry.get("convention"),
            "components": {},
        }
        for name, component in (entry.get("components") or {}).items():
            summary["components"][name] = {
                "status": component.get("status"),
                "value": component.get("value"),
                "reason": component.get("reason"),
            }
        dupont[pid] = summary

    return {
        "chronological_periods": chrono_ids,
        "growth": growth,
        "margin_changes": margin_changes,
        "common_size": common_size,
        "horizontal": horizontal,
        "cagr": cagr,
        "dupont": dupont,
    }
