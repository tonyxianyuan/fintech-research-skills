"""Financial ratio analysis for normalized statements.

Ratios implemented in the Financial Calculator are computed through
``CalculatorAdapter`` (gross_margin, operating_margin, net_margin, roa, roe,
current_ratio, quick_ratio, cash_ratio, debt_to_equity, debt_to_assets,
equity_multiplier, interest_coverage). Ratios not present in the calculator
(DuPont decomposition, asset/receivables/inventory turnover) are computed
directly with explicit formulas documented in references/analysis_methods.md.

Conventions:
- Balance-sheet averages use (current + prior) / 2 only when the prior period
  is the immediately preceding fiscal year of the same period type. When that
  balance is unavailable the ratio is skipped (the ending-balance fallback is
  never silent). Passing ``balance_basis="ending"`` explicitly requests the
  ending-balance convention and records it in every affected ratio.
- ROE prefers parent-attributable profit divided by average equity attributable
  to owners when both are available; otherwise it falls back to consolidated net
  income divided by average total equity and records the basis.
- ROA is consolidated net income divided by average total assets (including
  non-controlling interests) and records the basis.
- Every ratio returns either status="computed" with its inputs and formula, or
  status="skipped" with a reason. Missing inputs are never defaulted.
"""
from __future__ import annotations

from typing import Any

from ..normalization import periods as periods_mod
from ..normalization.validator import get_value
from .calculator_adapter import CalculatorAdapter

PERCENT = "percent"
MULTIPLE = "multiple"
CURRENCY = "currency"

BALANCE_BASES = ("average", "ending")


def _skipped(
    reason: str,
    *,
    calculator: str | None = None,
    inputs: dict[str, Any] | None = None,
    input_fields: list[str] | None = None,
    display: str = MULTIPLE,
    formula: str | None = None,
    convention: str | None = None,
    periods_used: list[str] | None = None,
    basis: str | None = None,
) -> dict[str, Any]:
    return {
        "status": "skipped",
        "value": None,
        "reason": reason,
        "calculator": calculator,
        "method": "calculator" if calculator else "direct",
        "formula": formula,
        "inputs": inputs or {},
        "input_fields": input_fields or [],
        "display": display,
        "convention": convention,
        "periods_used": periods_used or [],
        "basis": basis,
    }


def _computed_direct(
    value: float,
    formula: str,
    inputs: dict[str, Any],
    input_fields: list[str],
    display: str,
    convention: str,
    periods_used: list[str],
    basis: str | None = None,
) -> dict[str, Any]:
    return {
        "status": "computed",
        "value": value,
        "reason": None,
        "calculator": None,
        "method": "direct",
        "formula": formula,
        "inputs": inputs,
        "input_fields": input_fields,
        "display": display,
        "convention": convention,
        "periods_used": periods_used,
        "basis": basis,
    }


def _from_calculator(
    calculator: CalculatorAdapter,
    name: str,
    inputs: dict[str, Any],
    input_fields: list[str],
    display: str,
    convention: str,
    periods_used: list[str],
    basis: str | None = None,
) -> dict[str, Any]:
    if not calculator.available:
        return _skipped(
            f"financial_calculator is unavailable: {calculator.unavailable_reason}",
            calculator=name, inputs=inputs, input_fields=input_fields, display=display,
            convention=convention, periods_used=periods_used, basis=basis,
        )
    try:
        envelope = calculator.calculate(name, inputs)
    except Exception as exc:  # calculator raises CalculationError subclasses
        message = getattr(exc, "message", None) or str(exc)
        return _skipped(
            message, calculator=name, inputs=inputs, input_fields=input_fields, display=display,
            convention=convention, periods_used=periods_used, basis=basis,
        )
    return {
        "status": "computed",
        "value": envelope["result"]["value"],
        "reason": None,
        "calculator": name,
        "method": "calculator",
        "formula": envelope["formula"],
        "inputs": inputs,
        "input_fields": input_fields,
        "display": display,
        "convention": convention,
        "periods_used": periods_used,
        "basis": basis,
        "calculator_assumptions": envelope.get("assumptions", []),
    }


def _required(statements: dict[str, Any], statement_type: str, fields: list[str], period_id: str) -> tuple[dict[str, float] | None, list[str]]:
    values: dict[str, float] = {}
    missing: list[str] = []
    for field in fields:
        value = get_value(statements, statement_type, field, period_id)
        if value is None:
            missing.append(field)
        else:
            values[field] = value
    return (values if not missing else None), missing


def _balance_pair(
    statements: dict[str, Any],
    statement_type: str,
    field: str,
    period_id: str,
    periods_by_id: dict[str, dict[str, Any]],
    balance_basis: str,
) -> tuple[float | None, list[str], str | None, str | None]:
    """Return (value, periods_used, convention, error_reason) for a balance.

    Default ``average`` convention requires current and immediately preceding
    fiscal-year balances of the same period type. The ending-balance convention
    is used only when explicitly requested with ``balance_basis="ending"``.
    """
    current = get_value(statements, statement_type, field, period_id)
    if current is None:
        return None, [], None, f"{field} is unavailable for {period_id}"
    if balance_basis == "ending":
        return (
            current,
            [period_id],
            f"ending {period_id} {field} (explicit ending-balance convention)",
            None,
        )
    current_period = periods_by_id.get(period_id)
    if current_period is None:
        return None, [], None, f"period metadata for {period_id} is unavailable"
    prior_period = periods_mod.prior_comparable_period(current_period, list(periods_by_id.values()))
    if prior_period is None or prior_period.get("id") == period_id:
        year = current_period.get("fiscal_year")
        expected_prior = (
            periods_mod.build_period_id(year - 1, current_period.get("period_type") or "annual")
            if isinstance(year, int) else "the prior fiscal year"
        )
        return (
            None, [], None,
            f"{field} is unavailable for the prior comparable period {expected_prior} of {period_id} "
            "(average-balance convention requires the immediately preceding fiscal year of the same period type; "
            "ending-balance fallback is disabled unless explicitly requested)",
        )
    prior_id = prior_period["id"]
    prior = get_value(statements, statement_type, field, prior_id)
    if prior is None:
        return (
            None, [], None,
            f"{field} is missing for the prior comparable period {prior_id} "
            f"(required to average {period_id} and {prior_id} balances; ending-balance fallback is disabled "
            "unless explicitly requested)",
        )
    return (
        (current + prior) / 2.0,
        [period_id, prior_id],
        f"average of {period_id} and {prior_id} {field}",
        None,
    )


def _roe_basis(
    statements: dict[str, Any],
    period_id: str,
    periods_by_id: dict[str, dict[str, Any]],
    balance_basis: str,
) -> tuple[dict[str, Any] | None, str | None]:
    """Select parent-attributable ROE inputs when available, else consolidated."""
    errors: list[str] = []
    for basis, profit_field, equity_field, label in (
        ("parent_attributable", "profit_attributable_to_owners", "equity_attributable_to_owners", "parent-attributable"),
        ("consolidated", "net_income", "total_equity", "consolidated, including NCI"),
    ):
        profit = get_value(statements, "income_statement", profit_field, period_id)
        avg_equity, equity_periods, equity_convention, equity_reason = _balance_pair(
            statements, "balance_sheet", equity_field, period_id, periods_by_id, balance_basis,
        )
        if profit is not None and avg_equity is not None:
            return {
                "basis": basis,
                "basis_label": label,
                "profit_field": profit_field,
                "profit": profit,
                "equity_field": equity_field,
                "equity": avg_equity,
                "equity_periods": equity_periods,
                "equity_convention": equity_convention,
            }, None
        missing_parts: list[str] = []
        if profit is None:
            missing_parts.append(f"{profit_field} is unavailable for {period_id}")
        if equity_reason:
            missing_parts.append(equity_reason)
        errors.append(f"{basis} basis: " + "; ".join(missing_parts))
    reason = (
        "ROE requires profit and a valid equity balance for the same basis "
        "(parent-attributable preferred, consolidated fallback): " + " | ".join(errors)
    )
    return None, reason


def _profitability(
    statements: dict[str, Any],
    period_id: str,
    periods_by_id: dict[str, dict[str, Any]],
    balance_basis: str,
    calculator: CalculatorAdapter,
) -> dict[str, Any]:
    results: dict[str, Any] = {}

    # Gross margin
    values, missing = _required(statements, "income_statement", ["revenue", "cost_of_revenue"], period_id)
    if values:
        results["gross_margin"] = _from_calculator(
            calculator, "gross_margin",
            {"revenue": values["revenue"], "cost_of_goods_sold": values["cost_of_revenue"]},
            ["revenue", "cost_of_revenue"], PERCENT,
            "Gross margin = (Revenue - Cost of revenue) / Revenue", [period_id],
        )
    else:
        revenue = get_value(statements, "income_statement", "revenue", period_id)
        gross = get_value(statements, "income_statement", "gross_profit", period_id)
        if missing == ["cost_of_revenue"] and revenue is not None and gross is not None and revenue > 0:
            results["gross_margin"] = _computed_direct(
                gross / revenue,
                "Gross margin = Reported gross profit / Revenue (cost of revenue unavailable)",
                {"gross_profit": gross, "revenue": revenue}, ["gross_profit", "revenue"], PERCENT,
                "Reported gross profit divided by revenue", [period_id],
            )
        else:
            results["gross_margin"] = _skipped(
                f"Missing input(s) for gross margin: {', '.join(missing)}",
                calculator="gross_margin", input_fields=["revenue", "cost_of_revenue"], display=PERCENT,
            )

    # Operating margin (reported operating income is the EBIT proxy)
    values, missing = _required(statements, "income_statement", ["revenue", "operating_income"], period_id)
    if values:
        results["operating_margin"] = _from_calculator(
            calculator, "operating_margin",
            {"revenue": values["revenue"], "operating_income": values["operating_income"]},
            ["revenue", "operating_income"], PERCENT,
            "Operating margin = Operating income (EBIT proxy) / Revenue", [period_id],
        )
    else:
        results["operating_margin"] = _skipped(
            f"Missing input(s) for operating margin: {', '.join(missing)}",
            calculator="operating_margin", input_fields=["revenue", "operating_income"], display=PERCENT,
        )

    # Net margin (consolidated net income including NCI)
    values, missing = _required(statements, "income_statement", ["revenue", "net_income"], period_id)
    if values:
        results["net_margin"] = _from_calculator(
            calculator, "net_margin",
            {"revenue": values["revenue"], "net_income": values["net_income"]},
            ["revenue", "net_income"], PERCENT,
            "Net margin = Net income (consolidated, including NCI) / Revenue", [period_id],
            basis="consolidated",
        )
    else:
        results["net_margin"] = _skipped(
            f"Missing input(s) for net margin: {', '.join(missing)}",
            calculator="net_margin", input_fields=["revenue", "net_income"], display=PERCENT,
            basis="consolidated",
        )

    # ROA with average total assets (consolidated net income including NCI)
    net_income = get_value(statements, "income_statement", "net_income", period_id)
    avg_assets, asset_periods, asset_convention, asset_reason = _balance_pair(
        statements, "balance_sheet", "total_assets", period_id, periods_by_id, balance_basis,
    )
    if net_income is not None and avg_assets is not None:
        results["roa"] = _from_calculator(
            calculator, "roa",
            {"net_income": net_income, "total_assets": avg_assets},
            ["net_income", "total_assets"], PERCENT,
            f"ROA = Net income (consolidated, including NCI) / {asset_convention}", asset_periods,
            basis="consolidated",
        )
        results["roa"]["convention"] = f"Net income (consolidated, including NCI) / {asset_convention}"
    else:
        missing_parts: list[str] = []
        if net_income is None:
            missing_parts.append(f"net_income is unavailable for {period_id}")
        if avg_assets is None and asset_reason:
            missing_parts.append(asset_reason)
        results["roa"] = _skipped(
            "Missing input(s) for ROA: " + "; ".join(missing_parts),
            calculator="roa", input_fields=["net_income", "total_assets"], display=PERCENT,
            periods_used=asset_periods, basis="consolidated",
        )

    # ROE: parent-attributable when available, else consolidated; average equity.
    roe_inputs, roe_error = _roe_basis(statements, period_id, periods_by_id, balance_basis)
    if roe_inputs is not None:
        convention = (
            f"ROE ({roe_inputs['basis_label']}) = {roe_inputs['profit_field']} / "
            f"{roe_inputs['equity_convention']}"
        )
        results["roe"] = _from_calculator(
            calculator, "roe",
            {"net_income": roe_inputs["profit"], "shareholders_equity": roe_inputs["equity"]},
            [roe_inputs["profit_field"], roe_inputs["equity_field"]], PERCENT,
            convention, roe_inputs["equity_periods"], basis=roe_inputs["basis"],
        )
        results["roe"]["convention"] = convention
        results["roe"]["profit_field"] = roe_inputs["profit_field"]
        results["roe"]["equity_field"] = roe_inputs["equity_field"]
    else:
        results["roe"] = _skipped(
            roe_error or "Missing inputs for ROE.",
            calculator="roe", input_fields=["profit_attributable_to_owners", "equity_attributable_to_owners",
                                             "net_income", "total_equity"],
            display=PERCENT, basis=None,
        )

    # DuPont decomposition uses the same profit/equity basis as ROE so that the
    # product reconciles to the reported ROE.
    dupont_input_fields = ["revenue", "total_assets", "profit_attributable_to_owners", "equity_attributable_to_owners",
                           "net_income", "total_equity"]
    revenue = get_value(statements, "income_statement", "revenue", period_id)
    dupont_missing: list[str] = []
    if revenue is None:
        dupont_missing.append(f"revenue is unavailable for {period_id}")
    elif revenue <= 0:
        dupont_missing.append(f"revenue must be positive for DuPont (got {revenue:g})")
    if avg_assets is None:
        dupont_missing.append(asset_reason or f"total_assets is unavailable for {period_id}")
    elif avg_assets <= 0:
        dupont_missing.append(f"average total assets must be positive for DuPont (got {avg_assets:g})")
    if roe_inputs is None:
        dupont_missing.append(roe_error or "ROE profit/equity inputs are unavailable")
    if dupont_missing:
        results["dupont"] = _skipped(
            "Missing input(s) for DuPont analysis: " + "; ".join(dupont_missing),
            input_fields=dupont_input_fields, display=PERCENT,
            formula="ROE = Profit margin x Asset turnover x Equity multiplier",
            basis=roe_inputs["basis"] if roe_inputs else None,
        )
    else:
        components: dict[str, Any] = {}
        components["net_margin"] = _from_calculator(
            calculator, "net_margin", {"revenue": revenue, "net_income": roe_inputs["profit"]},
            ["revenue", roe_inputs["profit_field"]], PERCENT,
            f"Profit margin (ROE basis: {roe_inputs['basis_label']}) = {roe_inputs['profit_field']} / Revenue",
            [period_id], basis=roe_inputs["basis"],
        )
        components["asset_turnover"] = _computed_direct(
            revenue / avg_assets,
            "Asset turnover = Revenue / Average total assets",
            {"revenue": revenue, "total_assets": avg_assets}, ["revenue", "total_assets"], MULTIPLE,
            asset_convention, asset_periods, basis="average" if balance_basis == "average" else "ending",
        )
        components["equity_multiplier"] = _from_calculator(
            calculator, "equity_multiplier", {"total_assets": avg_assets, "shareholders_equity": roe_inputs["equity"]},
            ["total_assets", roe_inputs["equity_field"]], MULTIPLE,
            f"Equity multiplier = {asset_convention} / {roe_inputs['equity_convention']}",
            sorted(set(asset_periods) | set(roe_inputs["equity_periods"]), key=lambda pid: asset_periods.index(pid) if pid in asset_periods else 99),
            basis="average" if balance_basis == "average" else "ending",
        )
        failed = [name for name, entry in components.items() if entry["status"] != "computed"]
        if failed:
            reasons = "; ".join(f"{name}: {components[name]['reason']}" for name in failed)
            results["dupont"] = _skipped(
                f"DuPont component(s) unavailable -> {reasons}",
                input_fields=dupont_input_fields, display=PERCENT,
                formula="ROE = Profit margin x Asset turnover x Equity multiplier",
                basis=roe_inputs["basis"],
            )
        else:
            value = (
                components["net_margin"]["value"]
                * components["asset_turnover"]["value"]
                * components["equity_multiplier"]["value"]
            )
            results["dupont"] = {
                "status": "computed",
                "value": value,
                "reason": None,
                "calculator": "net_margin+equity_multiplier (composed)",
                "method": "composed",
                "formula": "ROE = Profit margin x Asset turnover x Equity multiplier",
                "inputs": {
                    "net_margin": components["net_margin"]["value"],
                    "asset_turnover": components["asset_turnover"]["value"],
                    "equity_multiplier": components["equity_multiplier"]["value"],
                },
                "input_fields": dupont_input_fields,
                "display": PERCENT,
                "convention": (
                    f"DuPont ({roe_inputs['basis_label']} ROE basis): profit margin uses {roe_inputs['profit_field']}; "
                    f"asset turnover uses {asset_convention}; equity multiplier uses {roe_inputs['equity_convention']}"
                ),
                "periods_used": sorted(set(asset_periods) | set(roe_inputs["equity_periods"])),
                "basis": roe_inputs["basis"],
                "components": components,
            }
    return results


def _liquidity(statements: dict[str, Any], period_id: str, calculator: CalculatorAdapter) -> dict[str, Any]:
    results: dict[str, Any] = {}
    ca = get_value(statements, "balance_sheet", "current_assets", period_id)
    cl = get_value(statements, "balance_sheet", "current_liabilities", period_id)
    cash = get_value(statements, "balance_sheet", "cash_and_cash_equivalents", period_id)
    inventory = get_value(statements, "balance_sheet", "inventory", period_id)

    if ca is not None and cl is not None:
        results["current_ratio"] = _from_calculator(
            calculator, "current_ratio", {"current_assets": ca, "current_liabilities": cl},
            ["current_assets", "current_liabilities"], MULTIPLE,
            "Current ratio = Current assets / Current liabilities", [period_id],
        )
    else:
        missing = [name for name, value in (("current_assets", ca), ("current_liabilities", cl)) if value is None]
        results["current_ratio"] = _skipped(
            f"Missing input(s) for current ratio: {', '.join(missing)}",
            calculator="current_ratio", input_fields=["current_assets", "current_liabilities"], display=MULTIPLE,
        )

    if ca is not None and cl is not None and inventory is not None:
        results["quick_ratio"] = _from_calculator(
            calculator, "quick_ratio", {"current_assets": ca, "inventory": inventory, "current_liabilities": cl},
            ["current_assets", "inventory", "current_liabilities"], MULTIPLE,
            "Quick ratio = (Current assets - Inventory) / Current liabilities", [period_id],
        )
    elif inventory is None:
        results["quick_ratio"] = _skipped(
            "Inventory is unavailable for this period; quick ratio is not computed (inventory is not assumed to be zero).",
            calculator="quick_ratio", input_fields=["current_assets", "inventory", "current_liabilities"], display=MULTIPLE,
        )
    else:
        missing = [name for name, value in (("current_assets", ca), ("current_liabilities", cl)) if value is None]
        results["quick_ratio"] = _skipped(
            f"Missing input(s) for quick ratio: {', '.join(missing)}",
            calculator="quick_ratio", input_fields=["current_assets", "inventory", "current_liabilities"], display=MULTIPLE,
        )

    if cash is not None and cl is not None:
        results["cash_ratio"] = _from_calculator(
            calculator, "cash_ratio", {"cash_and_equivalents": cash, "current_liabilities": cl},
            ["cash_and_cash_equivalents", "current_liabilities"], MULTIPLE,
            "Cash ratio = Cash and cash equivalents / Current liabilities", [period_id],
        )
    else:
        missing = [name for name, value in (("cash_and_cash_equivalents", cash), ("current_liabilities", cl)) if value is None]
        results["cash_ratio"] = _skipped(
            f"Missing input(s) for cash ratio: {', '.join(missing)}",
            calculator="cash_ratio", input_fields=["cash_and_cash_equivalents", "current_liabilities"], display=MULTIPLE,
        )
    return results


def _solvency(statements: dict[str, Any], period_id: str, calculator: CalculatorAdapter) -> dict[str, Any]:
    results: dict[str, Any] = {}
    total_debt = get_value(statements, "balance_sheet", "total_debt", period_id)
    total_equity = get_value(statements, "balance_sheet", "total_equity", period_id)
    total_assets = get_value(statements, "balance_sheet", "total_assets", period_id)
    operating_income = get_value(statements, "income_statement", "operating_income", period_id)
    interest_expense = get_value(statements, "income_statement", "interest_expense", period_id)

    if total_debt is not None and total_equity is not None:
        results["debt_to_equity"] = _from_calculator(
            calculator, "debt_to_equity", {"total_debt": total_debt, "shareholders_equity": total_equity},
            ["total_debt", "total_equity"], MULTIPLE,
            "Debt-to-equity = Total debt / Total equity (consolidated, including NCI)", [period_id],
            basis="consolidated",
        )
        results["debt_to_equity"]["convention"] = "Total debt / Total equity (consolidated, including NCI); period-end balances"
    else:
        missing = [name for name, value in (("total_debt", total_debt), ("total_equity", total_equity)) if value is None]
        results["debt_to_equity"] = _skipped(
            f"Missing input(s) for debt-to-equity: {', '.join(missing)}",
            calculator="debt_to_equity", input_fields=["total_debt", "total_equity"], display=MULTIPLE,
            basis="consolidated",
        )

    if total_debt is not None and total_assets is not None:
        results["debt_to_assets"] = _from_calculator(
            calculator, "debt_to_assets", {"total_debt": total_debt, "total_assets": total_assets},
            ["total_debt", "total_assets"], MULTIPLE,
            "Debt-to-assets = Total debt / Total assets (period-end balances)", [period_id],
            basis="period_end",
        )
        results["debt_to_assets"]["convention"] = "Total debt / Total assets; period-end balances"
    else:
        missing = [name for name, value in (("total_debt", total_debt), ("total_assets", total_assets)) if value is None]
        results["debt_to_assets"] = _skipped(
            f"Missing input(s) for debt-to-assets: {', '.join(missing)}",
            calculator="debt_to_assets", input_fields=["total_debt", "total_assets"], display=MULTIPLE,
            basis="period_end",
        )

    if total_assets is not None and total_equity is not None:
        results["equity_multiplier"] = _from_calculator(
            calculator, "equity_multiplier", {"total_assets": total_assets, "shareholders_equity": total_equity},
            ["total_assets", "total_equity"], MULTIPLE,
            "Equity multiplier (period-end) = Total assets / Total equity (consolidated, including NCI)", [period_id],
            basis="period_end",
        )
        results["equity_multiplier"]["convention"] = (
            "Period-end balance sheet values: Total assets / Total equity (consolidated, including NCI). "
            "Distinct from the average-balance equity multiplier used inside DuPont."
        )
    else:
        missing = [name for name, value in (("total_assets", total_assets), ("total_equity", total_equity)) if value is None]
        results["equity_multiplier"] = _skipped(
            f"Missing input(s) for equity multiplier: {', '.join(missing)}",
            calculator="equity_multiplier", input_fields=["total_assets", "total_equity"], display=MULTIPLE,
            basis="period_end",
        )

    if operating_income is not None and interest_expense is not None:
        results["interest_coverage"] = _from_calculator(
            calculator, "interest_coverage", {"ebit": operating_income, "interest_expense": interest_expense},
            ["operating_income", "interest_expense"], MULTIPLE,
            "Interest coverage = Operating income (EBIT proxy) / Interest expense", [period_id],
        )
        results["interest_coverage"]["convention"] = "EBIT proxy is reported operating income; interest expense is the reported interest/finance cost line"
    else:
        missing = [name for name, value in (("operating_income", operating_income), ("interest_expense", interest_expense)) if value is None]
        results["interest_coverage"] = _skipped(
            f"Missing input(s) for interest coverage: {', '.join(missing)}",
            calculator="interest_coverage", input_fields=["operating_income", "interest_expense"], display=MULTIPLE,
        )
    return results


def _efficiency(
    statements: dict[str, Any],
    period_id: str,
    periods_by_id: dict[str, dict[str, Any]],
    balance_basis: str,
) -> dict[str, Any]:
    results: dict[str, Any] = {}
    revenue = get_value(statements, "income_statement", "revenue", period_id)
    cost_of_revenue = get_value(statements, "income_statement", "cost_of_revenue", period_id)

    avg_assets, asset_periods, asset_convention, asset_reason = _balance_pair(
        statements, "balance_sheet", "total_assets", period_id, periods_by_id, balance_basis,
    )
    if revenue is not None and avg_assets is not None and avg_assets > 0:
        results["asset_turnover"] = _computed_direct(
            revenue / avg_assets, "Asset turnover = Revenue / Average total assets",
            {"revenue": revenue, "total_assets": avg_assets}, ["revenue", "total_assets"], MULTIPLE,
            asset_convention, asset_periods, basis="average" if balance_basis == "average" else "ending",
        )
    else:
        parts = []
        if revenue is None:
            parts.append(f"revenue is unavailable for {period_id}")
        if avg_assets is None and asset_reason:
            parts.append(asset_reason)
        elif avg_assets is not None and avg_assets <= 0:
            parts.append("Average total assets must be positive.")
        results["asset_turnover"] = _skipped(
            "Missing input(s) for asset turnover: " + "; ".join(parts),
            input_fields=["revenue", "total_assets"], display=MULTIPLE,
        )

    avg_receivables, ar_periods, ar_convention, ar_reason = _balance_pair(
        statements, "balance_sheet", "accounts_receivable", period_id, periods_by_id, balance_basis,
    )
    if revenue is not None and avg_receivables is not None and avg_receivables > 0:
        results["receivables_turnover"] = _computed_direct(
            revenue / avg_receivables, "Receivables turnover = Revenue / Average accounts receivable",
            {"revenue": revenue, "accounts_receivable": avg_receivables}, ["revenue", "accounts_receivable"], MULTIPLE,
            ar_convention, ar_periods, basis="average" if balance_basis == "average" else "ending",
        )
    else:
        parts = []
        if revenue is None:
            parts.append(f"revenue is unavailable for {period_id}")
        if avg_receivables is None and ar_reason:
            parts.append(ar_reason)
        elif avg_receivables is not None and avg_receivables <= 0:
            parts.append("Average accounts receivable must be positive.")
        results["receivables_turnover"] = _skipped(
            "Missing input(s) for receivables turnover: " + "; ".join(parts),
            input_fields=["revenue", "accounts_receivable"], display=MULTIPLE,
        )

    avg_inventory, inv_periods, inv_convention, inv_reason = _balance_pair(
        statements, "balance_sheet", "inventory", period_id, periods_by_id, balance_basis,
    )
    if cost_of_revenue is not None and avg_inventory is not None and avg_inventory > 0:
        results["inventory_turnover"] = _computed_direct(
            cost_of_revenue / avg_inventory, "Inventory turnover = Cost of revenue / Average inventory",
            {"cost_of_revenue": cost_of_revenue, "inventory": avg_inventory}, ["cost_of_revenue", "inventory"], MULTIPLE,
            inv_convention, inv_periods, basis="average" if balance_basis == "average" else "ending",
        )
    else:
        parts = []
        if cost_of_revenue is None:
            parts.append(f"cost_of_revenue is unavailable for {period_id}")
        if avg_inventory is None and inv_reason:
            parts.append(inv_reason)
        elif avg_inventory is not None and avg_inventory <= 0:
            parts.append("Average inventory must be positive.")
        results["inventory_turnover"] = _skipped(
            "Missing input(s) for inventory turnover: " + "; ".join(parts),
            input_fields=["cost_of_revenue", "inventory"], display=MULTIPLE,
        )
    return results


def compute_ratios(
    statements: dict[str, Any],
    periods: list[dict[str, Any]],
    calculator: CalculatorAdapter,
    cash_flow_metrics: dict[str, Any] | None = None,
    balance_basis: str = "average",
) -> dict[str, Any]:
    """Compute all ratio categories for every period."""
    if balance_basis not in BALANCE_BASES:
        raise ValueError(f"Unsupported balance basis '{balance_basis}'. Expected one of {BALANCE_BASES}.")
    periods_by_id = {period["id"]: period for period in periods}
    ratios: dict[str, Any] = {}
    for period in periods:
        pid = period["id"]
        ratios[pid] = {
            "profitability": _profitability(statements, pid, periods_by_id, balance_basis, calculator),
            "liquidity": _liquidity(statements, pid, calculator),
            "solvency": _solvency(statements, pid, calculator),
            "cash_flow": (cash_flow_metrics or {}).get(pid, {}),
            "efficiency": _efficiency(statements, pid, periods_by_id, balance_basis),
        }
    return ratios
