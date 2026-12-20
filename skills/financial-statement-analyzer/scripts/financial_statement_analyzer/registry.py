"""Public metadata catalog for downstream Skills (Stock Comparison, Research Assistant).

Provides machine-readable field definitions and ratio metadata without
importing or executing any analysis.
"""
from __future__ import annotations

from typing import Any

from .adapters import get_adapter
from .models import SCHEMA_VERSION, STATEMENT_TYPES, SUPPORTED_ACCOUNTING_STANDARDS, SUPPORTED_FORMATS
from .normalization.field_mapping import FIELD_SPECS, SPECS_BY_STATEMENT


def describe_fields(statement_type: str | None = None) -> list[dict[str, Any]]:
    """Return field metadata, optionally filtered by statement type."""
    types = (statement_type,) if statement_type else STATEMENT_TYPES
    fields: list[dict[str, Any]] = []
    for stype in types:
        if stype not in SPECS_BY_STATEMENT:
            continue
        for spec in SPECS_BY_STATEMENT[stype]:
            fields.append({
                "name": spec.name,
                "statement": spec.statement,
                "label": spec.label,
                "description": spec.description,
                "kind": spec.kind,
                "unit": spec.unit,
                "sign_convention": spec.sign,
                "aggregation": spec.aggregation,
                "sections": list(spec.sections) if spec.sections else None,
            })
    if statement_type is None or statement_type == "balance_sheet":
        fields.append({
            "name": "total_debt",
            "statement": "balance_sheet",
            "label": "Total Debt",
            "description": "Derived as short_term_debt + long_term_debt from reported debt components (lease liabilities excluded).",
            "kind": "stock",
            "unit": "money",
            "sign_convention": "as_reported",
            "aggregation": "derived",
            "sections": None,
        })
    if statement_type is None or statement_type == "cash_flow":
        fields.append({
            "name": "free_cash_flow",
            "statement": "cash_flow",
            "label": "Free Cash Flow",
            "description": "Analysis metric derived as operating_cash_flow - capital_expenditure (capital expenditure is a positive magnitude).",
            "kind": "flow",
            "unit": "money",
            "sign_convention": "as_reported",
            "aggregation": "derived",
            "sections": None,
        })
    return fields


RATIO_CATALOG: dict[str, list[dict[str, Any]]] = {
    "profitability": [
        {"name": "gross_margin", "display": "percent", "calculator": "gross_margin", "inputs": ["revenue", "cost_of_revenue"]},
        {"name": "operating_margin", "display": "percent", "calculator": "operating_margin", "inputs": ["revenue", "operating_income"]},
        {"name": "net_margin", "display": "percent", "calculator": "net_margin", "inputs": ["revenue", "net_income"]},
        {"name": "roa", "display": "percent", "calculator": "roa", "inputs": ["net_income (consolidated, including NCI)", "average total_assets"], "basis": "consolidated"},
        {"name": "roe", "display": "percent", "calculator": "roe", "inputs": ["profit_attributable_to_owners (preferred) or net_income", "average equity_attributable_to_owners (preferred) or total_equity"], "basis": "parent_attributable when available, else consolidated"},
        {"name": "dupont", "display": "percent", "calculator": "composed", "inputs": ["profit margin (ROE basis)", "asset_turnover (average)", "equity_multiplier (average)"], "basis": "same as ROE"},
    ],
    "liquidity": [
        {"name": "current_ratio", "display": "multiple", "calculator": "current_ratio", "inputs": ["current_assets", "current_liabilities"]},
        {"name": "quick_ratio", "display": "multiple", "calculator": "quick_ratio", "inputs": ["current_assets", "inventory", "current_liabilities"]},
        {"name": "cash_ratio", "display": "multiple", "calculator": "cash_ratio", "inputs": ["cash_and_cash_equivalents", "current_liabilities"]},
    ],
    "solvency": [
        {"name": "debt_to_equity", "display": "multiple", "calculator": "debt_to_equity", "inputs": ["total_debt", "total_equity"]},
        {"name": "debt_to_assets", "display": "multiple", "calculator": "debt_to_assets", "inputs": ["total_debt", "total_assets"]},
        {"name": "equity_multiplier", "display": "multiple", "calculator": "equity_multiplier", "inputs": ["total_assets", "total_equity"]},
        {"name": "interest_coverage", "display": "multiple", "calculator": "interest_coverage", "inputs": ["operating_income", "interest_expense"]},
    ],
    "cash_flow": [
        {"name": "operating_cash_flow", "display": "currency", "calculator": None, "inputs": ["operating_cash_flow"]},
        {"name": "free_cash_flow", "display": "currency", "calculator": None, "inputs": ["operating_cash_flow", "capital_expenditure"]},
        {"name": "ocf_margin", "display": "percent", "calculator": None, "inputs": ["operating_cash_flow", "revenue"]},
        {"name": "fcf_margin", "display": "percent", "calculator": None, "inputs": ["free_cash_flow", "revenue"]},
        {"name": "cash_conversion", "display": "percent", "calculator": None, "inputs": ["operating_cash_flow", "net_income"]},
        {"name": "fcf_conversion", "display": "percent", "calculator": None, "inputs": ["free_cash_flow", "net_income"]},
        {"name": "capex_to_revenue", "display": "percent", "calculator": None, "inputs": ["capital_expenditure", "revenue"]},
        {"name": "capex_to_ocf", "display": "multiple", "calculator": None, "inputs": ["capital_expenditure", "operating_cash_flow"]},
    ],
    "efficiency": [
        {"name": "asset_turnover", "display": "multiple", "calculator": None, "inputs": ["revenue", "average total_assets"]},
        {"name": "receivables_turnover", "display": "multiple", "calculator": None, "inputs": ["revenue", "average accounts_receivable"]},
        {"name": "inventory_turnover", "display": "multiple", "calculator": None, "inputs": ["cost_of_revenue", "average inventory"]},
    ],
}


def list_ratios(category: str | None = None) -> list[dict[str, Any]]:
    if category is not None:
        return list(RATIO_CATALOG.get(category, []))
    result: list[dict[str, Any]] = []
    for items in RATIO_CATALOG.values():
        result.extend(items)
    return result


def get_capabilities() -> dict[str, Any]:
    """Describe formats, standards, statements, fields and ratios supported."""
    return {
        "schema_version": SCHEMA_VERSION,
        "input_formats": list(SUPPORTED_FORMATS),
        "accounting_standards": list(SUPPORTED_ACCOUNTING_STANDARDS),
        "statements": list(STATEMENT_TYPES),
        "fields": describe_fields(),
        "ratios": {category: [item["name"] for item in items] for category, items in RATIO_CATALOG.items()},
        "adapters": {key: get_adapter(key).describe() for key in ("us_gaap", "hkfrs_ifrs", "cas", "generic")},
        "field_count": len(FIELD_SPECS) + 1,
    }
