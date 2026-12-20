"""Cash flow analysis metrics derived from normalized statements.

All formulas are explicit, deterministic and return either a computed value
with its inputs or a skipped status with a reason. Free cash flow is defined
as Operating cash flow - Capital expenditure, where capital expenditure is a
positive magnitude (cash purchases of property, plant and equipment).
"""
from __future__ import annotations

from typing import Any

from ..normalization.validator import get_value

CURRENCY = "currency"
PERCENT = "percent"


def _metric(status: str, **fields: Any) -> dict[str, Any]:
    base = {
        "status": status,
        "value": None,
        "reason": None,
        "calculator": None,
        "method": "direct",
        "formula": None,
        "inputs": {},
        "input_fields": [],
        "display": CURRENCY,
        "convention": None,
        "periods_used": [],
    }
    base.update(fields)
    return base


def _computed(value: float, formula: str, inputs: dict[str, float], input_fields: list[str], display: str, period_id: str, convention: str | None = None) -> dict[str, Any]:
    return _metric(
        "computed", value=value, formula=formula, inputs=inputs, input_fields=input_fields,
        display=display, periods_used=[period_id], convention=convention,
    )


def _skipped(reason: str, input_fields: list[str], display: str, formula: str | None = None) -> dict[str, Any]:
    return _metric("skipped", reason=reason, input_fields=input_fields, display=display, formula=formula)


def compute_cash_flow_metrics(statements: dict[str, Any], periods: list[dict[str, Any]]) -> dict[str, Any]:
    """Return {period_id: {metric_name: entry}} for cash flow metrics."""
    results: dict[str, Any] = {}
    for period in periods:
        pid = period["id"]
        metrics: dict[str, Any] = {}
        ocf = get_value(statements, "cash_flow", "operating_cash_flow", pid)
        capex = get_value(statements, "cash_flow", "capital_expenditure", pid)
        revenue = get_value(statements, "income_statement", "revenue", pid)
        net_income = get_value(statements, "income_statement", "net_income", pid)

        if ocf is not None:
            metrics["operating_cash_flow"] = _computed(
                ocf, "Operating cash flow = Net cash from operating activities (as reported)",
                {"operating_cash_flow": ocf}, ["operating_cash_flow"], CURRENCY, pid,
            )
        else:
            metrics["operating_cash_flow"] = _skipped(
                "Operating cash flow is unavailable.", ["operating_cash_flow"], CURRENCY,
            )

        if ocf is not None and capex is not None:
            fcf = ocf - capex
            metrics["free_cash_flow"] = _computed(
                fcf, "Free cash flow = Operating cash flow - Capital expenditure",
                {"operating_cash_flow": ocf, "capital_expenditure": capex},
                ["operating_cash_flow", "capital_expenditure"], CURRENCY, pid,
            )
        else:
            missing = [name for name, value in (("operating_cash_flow", ocf), ("capital_expenditure", capex)) if value is None]
            metrics["free_cash_flow"] = _skipped(
                f"Missing input(s) for free cash flow: {', '.join(missing)}.",
                ["operating_cash_flow", "capital_expenditure"], CURRENCY,
                "Free cash flow = Operating cash flow - Capital expenditure",
            )

        if ocf is not None and revenue is not None and revenue > 0:
            metrics["ocf_margin"] = _computed(
                ocf / revenue, "OCF margin = Operating cash flow / Revenue",
                {"operating_cash_flow": ocf, "revenue": revenue}, ["operating_cash_flow", "revenue"], PERCENT, pid,
            )
        else:
            metrics["ocf_margin"] = _skipped(
                "Operating cash flow and positive revenue are required for the OCF margin.",
                ["operating_cash_flow", "revenue"], PERCENT, "OCF margin = Operating cash flow / Revenue",
            )

        if metrics["free_cash_flow"]["status"] == "computed" and revenue is not None and revenue > 0:
            fcf = metrics["free_cash_flow"]["value"]
            metrics["fcf_margin"] = _computed(
                fcf / revenue, "FCF margin = Free cash flow / Revenue",
                {"free_cash_flow": fcf, "revenue": revenue}, ["operating_cash_flow", "capital_expenditure", "revenue"], PERCENT, pid,
            )
        else:
            metrics["fcf_margin"] = _skipped(
                "Free cash flow and positive revenue are required for the FCF margin.",
                ["operating_cash_flow", "capital_expenditure", "revenue"], PERCENT, "FCF margin = Free cash flow / Revenue",
            )

        if ocf is not None and net_income is not None and net_income > 0:
            metrics["cash_conversion"] = _computed(
                ocf / net_income, "Cash conversion = Operating cash flow / Net income",
                {"operating_cash_flow": ocf, "net_income": net_income}, ["operating_cash_flow", "net_income"], PERCENT, pid,
            )
        else:
            reason = (
                "Net income is zero or negative; the cash conversion ratio is not meaningful."
                if net_income is not None and net_income <= 0
                else "Operating cash flow and net income are required for cash conversion."
            )
            metrics["cash_conversion"] = _skipped(
                reason, ["operating_cash_flow", "net_income"], PERCENT, "Cash conversion = Operating cash flow / Net income",
            )

        if metrics["free_cash_flow"]["status"] == "computed" and net_income is not None and net_income > 0:
            fcf = metrics["free_cash_flow"]["value"]
            metrics["fcf_conversion"] = _computed(
                fcf / net_income, "FCF conversion = Free cash flow / Net income",
                {"free_cash_flow": fcf, "net_income": net_income},
                ["operating_cash_flow", "capital_expenditure", "net_income"], PERCENT, pid,
            )
        else:
            reason = (
                "Net income is zero or negative; FCF conversion is not meaningful."
                if net_income is not None and net_income <= 0
                else "Free cash flow and net income are required for FCF conversion."
            )
            metrics["fcf_conversion"] = _skipped(
                reason, ["operating_cash_flow", "capital_expenditure", "net_income"], PERCENT,
                "FCF conversion = Free cash flow / Net income",
            )

        if capex is not None and revenue is not None and revenue > 0:
            metrics["capex_to_revenue"] = _computed(
                capex / revenue, "Capex to revenue = Capital expenditure / Revenue",
                {"capital_expenditure": capex, "revenue": revenue}, ["capital_expenditure", "revenue"], PERCENT, pid,
            )
        else:
            metrics["capex_to_revenue"] = _skipped(
                "Capital expenditure and positive revenue are required for capex to revenue.",
                ["capital_expenditure", "revenue"], PERCENT, "Capex to revenue = Capital expenditure / Revenue",
            )

        if capex is not None and ocf is not None and ocf > 0:
            metrics["capex_to_ocf"] = _computed(
                capex / ocf, "Capex to OCF = Capital expenditure / Operating cash flow",
                {"capital_expenditure": capex, "operating_cash_flow": ocf}, ["capital_expenditure", "operating_cash_flow"],
                "multiple", pid,
            )
        else:
            metrics["capex_to_ocf"] = _skipped(
                "Capital expenditure and positive operating cash flow are required for capex to OCF.",
                ["capital_expenditure", "operating_cash_flow"], "multiple", "Capex to OCF = Capital expenditure / Operating cash flow",
            )
        results[pid] = metrics
    return results
