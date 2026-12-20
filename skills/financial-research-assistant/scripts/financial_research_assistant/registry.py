"""Capability and task registry for the Financial Research Assistant.

Only capabilities registered here and mapped through the deterministic task
definitions can be executed. Plans never name callables, modules or arbitrary
code; they only select a registered task type and analysis flags.
"""
from __future__ import annotations

import copy
from typing import Any, Callable

from .models import (
    ANALYSIS_MODULES,
    EXECUTION_STATUSES,
    FINDING_STATUSES,
    FINDING_TYPES,
    FUNDAMENTAL_ANALYSIS_KEYS,
    METRIC_STATUSES,
    OUTPUT_LANGUAGES,
    REPORT_FORMATS,
    SCHEMA_VERSION,
    SKILL_NAME,
    SKILL_VERSION,
    TASK_TYPES,
)

CAPABILITIES: dict[str, dict[str, Any]] = {
    "calculate_financial_metric": {
        "name": "calculate_financial_metric",
        "title": "Calculate financial metric",
        "description": (
            "Execute one registered Financial Calculator calculation (for example WACC, CAPM, "
            "NPV, IRR, DCF or a financial ratio) with explicit user-supplied inputs and report "
            "its envelope as evidence."
        ),
        "skill": "financial-calculator",
        "required_inputs": ["calculation", "inputs"],
        "optional_inputs": ["rate_unit"],
        "outputs": ["calculation_envelope", "evidence", "findings"],
        "dependencies": [],
        "validation": [
            "calculation must name a registered Financial Calculator calculation",
            "inputs must be a JSON object containing every required parameter of that calculation",
            "unknown parameters, non-finite numbers and invalid rate units are rejected",
        ],
        "task_types": ["financial_calculation"],
    },
    "analyze_financial_statements": {
        "name": "analyze_financial_statements",
        "title": "Analyze financial statements",
        "description": (
            "Analyze one company's financial statements through the Financial Statement "
            "Analyzer (PDF, XLSX, CSV, JSON, normalized payload or completed analyzer result) "
            "and expose selected ratio categories with provenance."
        ),
        "skill": "financial-statement-analyzer",
        "required_inputs": ["companies[0].financial_report"],
        "optional_inputs": ["analysis", "period", "companies[0].name", "companies[0].market"],
        "outputs": ["financial_analysis", "evidence", "findings"],
        "dependencies": [],
        "validation": [
            "exactly one company with a local financial report is required",
            "only profitability, liquidity, leverage, cash_flow and efficiency analysis flags are supported",
            "the reporting period must exist in the analyzed statements when explicitly requested",
            "upstream warnings, missing data, validation failures and limitations are preserved",
        ],
        "task_types": ["company_analysis"],
    },
    "compare_companies": {
        "name": "compare_companies",
        "title": "Compare companies (fundamentals and valuation)",
        "description": (
            "Compare two or more US-listed and/or Hong Kong-listed companies through Stock "
            "Comparison using user-supplied financial statements, optional market snapshots, "
            "manual FX rates and optional comparison currency."
        ),
        "skill": "stock-comparison",
        "required_inputs": ["companies (at least two)", "companies[].financial_report"],
        "optional_inputs": ["market_data.snapshots", "market_data.fx_rates", "period", "comparison_currency", "options"],
        "outputs": ["financial_analysis", "valuation_analysis", "evidence", "findings"],
        "dependencies": [],
        "validation": [
            "at least two distinct company tickers are required",
            "financial reports are required for every company when fundamental or valuation analysis is requested",
            "valuation requires market_data.snapshots; FX conversions require explicit fx_rates",
            "accounting standard, basis, period, currency and comparability rules follow Stock Comparison",
        ],
        "task_types": ["company_comparison", "comprehensive_research"],
    },
    "analyze_historical_performance": {
        "name": "analyze_historical_performance",
        "title": "Analyze historical market performance and risk",
        "description": (
            "Compare historical price performance, volatility, maximum drawdown, Sharpe ratio, "
            "correlation and beta through Stock Comparison using only user-supplied local price "
            "series, optional benchmarks and an optional risk-free rate."
        ),
        "skill": "stock-comparison",
        "required_inputs": ["companies (at least two)", "market_data.prices"],
        "optional_inputs": ["market_data.benchmarks", "market_data.risk_free_rate", "options"],
        "outputs": ["historical_performance", "risk_analysis", "evidence", "findings"],
        "dependencies": [],
        "validation": [
            "financial statements are not required for historical price analysis",
            "price series are required for every requested company and use local trading currencies",
            "missing prices are never forward-filled; close prices exclude dividends unless adjusted close is requested",
            "benchmark data enables beta; a risk-free rate enables Sharpe ratio",
        ],
        "task_types": ["company_comparison", "historical_performance", "comprehensive_research"],
    },
    "generate_research_report": {
        "name": "generate_research_report",
        "title": "Generate research report",
        "description": (
            "Verify the structured research result and render deterministic JSON or Markdown "
            "sections containing only evidence-supported content."
        ),
        "skill": "financial-research-assistant",
        "required_inputs": ["structured_research_result"],
        "optional_inputs": ["format"],
        "outputs": ["json_report", "markdown_report"],
        "dependencies": ["at least one completed analysis capability"],
        "validation": [
            "evidence and finding references must pass deterministic verification",
            "numbers must be finite and JSON-safe",
            "sections without supporting evidence are omitted",
        ],
        "task_types": list(TASK_TYPES),
    },
}

TASK_DEFINITIONS: dict[str, dict[str, Any]] = {
    "financial_calculation": {
        "task_type": "financial_calculation",
        "description": "Run one registered Financial Calculator calculation.",
        "capabilities": ["calculate_financial_metric"],
        "modules": ["financial_calculation"],
        "analysis_keys": [],
        "company_scope": "none",
        "allowed_plan_fields": [
            "request_id", "task_type", "calculation", "inputs", "rate_unit", "output", "licensing",
        ],
    },
    "company_analysis": {
        "task_type": "company_analysis",
        "description": "Analyze one company's financial statements through the Financial Statement Analyzer.",
        "capabilities": ["analyze_financial_statements"],
        "modules": ["financial_analysis"],
        "analysis_keys": list(FUNDAMENTAL_ANALYSIS_KEYS),
        "company_scope": "one",
        "allowed_plan_fields": [
            "request_id", "task_type", "companies", "analysis", "period", "output", "licensing",
        ],
    },
    "company_comparison": {
        "task_type": "company_comparison",
        "description": "Compare two or more companies' fundamentals, valuation and/or market performance.",
        "capabilities": ["compare_companies", "analyze_historical_performance"],
        "modules": ["financial_analysis", "valuation_analysis", "historical_performance", "risk_analysis"],
        "analysis_keys": list(ANALYSIS_MODULES),
        "company_scope": "many",
        "allowed_plan_fields": [
            "request_id", "task_type", "companies", "market_data", "analysis", "options",
            "period", "comparison_currency", "risk_free_rate", "output", "licensing",
        ],
    },
    "historical_performance": {
        "task_type": "historical_performance",
        "description": "Compare historical price performance and risk metrics without financial statements.",
        "capabilities": ["analyze_historical_performance"],
        "modules": ["historical_performance", "risk_analysis"],
        "analysis_keys": ["historical_performance", "risk"],
        "company_scope": "many",
        "allowed_plan_fields": [
            "request_id", "task_type", "companies", "market_data", "analysis", "options",
            "risk_free_rate", "output", "licensing",
        ],
    },
    "comprehensive_research": {
        "task_type": "comprehensive_research",
        "description": (
            "Combine fundamental comparison, valuation, historical performance and risk into one "
            "evidence-backed research result and report."
        ),
        "capabilities": ["compare_companies", "analyze_historical_performance"],
        "modules": ["financial_analysis", "valuation_analysis", "historical_performance", "risk_analysis"],
        "analysis_keys": list(ANALYSIS_MODULES),
        "company_scope": "many",
        "allowed_plan_fields": [
            "request_id", "task_type", "companies", "market_data", "analysis", "options",
            "period", "comparison_currency", "risk_free_rate", "output", "licensing",
        ],
    },
}

_HANDLERS: dict[str, Callable[..., Any]] = {}

_REQUIRED_CAPABILITY_FIELDS = (
    "name",
    "title",
    "description",
    "skill",
    "required_inputs",
    "optional_inputs",
    "outputs",
    "dependencies",
    "validation",
    "task_types",
)


def register_handler(name: str, handler: Callable[..., Any]) -> None:
    """Explicitly register the callable that executes a named capability."""
    if name not in CAPABILITIES:
        raise KeyError(f"Cannot register handler for unknown capability '{name}'.")
    if not callable(handler):
        raise TypeError(f"Handler for '{name}' must be callable.")
    _HANDLERS[name] = handler


def get_handler(name: str) -> Callable[..., Any] | None:
    """Return the registered handler for a capability, if any."""
    return _HANDLERS.get(name)


def register_capability(spec: dict[str, Any], handler: Callable[..., Any] | None = None) -> None:
    """Register a capability definition (for future extension) and optional handler."""
    if not isinstance(spec, dict):
        raise TypeError("Capability specification must be a dictionary.")
    missing = [field for field in _REQUIRED_CAPABILITY_FIELDS if field not in spec]
    if missing:
        raise ValueError(f"Capability specification is missing fields: {', '.join(missing)}.")
    name = spec["name"]
    if not isinstance(name, str) or not name:
        raise ValueError("Capability name must be a non-empty string.")
    if name in CAPABILITIES:
        raise ValueError(f"Capability '{name}' is already registered.")
    unknown_tasks = [task for task in spec["task_types"] if task not in TASK_DEFINITIONS]
    if unknown_tasks:
        raise ValueError(f"Capability '{name}' references unknown task types: {unknown_tasks}.")
    CAPABILITIES[name] = copy.deepcopy(spec)
    if handler is not None:
        register_handler(name, handler)


def get_capability(name: str) -> dict[str, Any]:
    """Return a copy of one capability definition."""
    if name not in CAPABILITIES:
        raise KeyError(f"Unknown capability: '{name}'.")
    return copy.deepcopy(CAPABILITIES[name])


def list_capabilities() -> list[dict[str, Any]]:
    """Return copies of all registered capability definitions in registration order."""
    return [copy.deepcopy(CAPABILITIES[name]) for name in CAPABILITIES]


def get_task_definition(task_type: str) -> dict[str, Any]:
    """Return a copy of one task definition."""
    if task_type not in TASK_DEFINITIONS:
        raise KeyError(f"Unknown task type: '{task_type}'.")
    return copy.deepcopy(TASK_DEFINITIONS[task_type])


def get_capabilities() -> dict[str, Any]:
    """Return machine-readable capability metadata for downstream consumers."""
    return {
        "name": SKILL_NAME,
        "version": SKILL_VERSION,
        "schema_version": SCHEMA_VERSION,
        "offline_only": True,
        "network_access": False,
        "llm_required": False,
        "automatic_data_retrieval": False,
        "task_types": list(TASK_TYPES),
        "execution_statuses": list(EXECUTION_STATUSES),
        "metric_statuses": list(METRIC_STATUSES),
        "finding_types": list(FINDING_TYPES),
        "finding_statuses": list(FINDING_STATUSES),
        "analysis_modules": list(ANALYSIS_MODULES),
        "output_formats": list(REPORT_FORMATS),
        "languages": list(OUTPUT_LANGUAGES),
        "capabilities": list_capabilities(),
        "task_definitions": copy.deepcopy(TASK_DEFINITIONS),
        "handler_capabilities": sorted(_HANDLERS),
        "notes": [
            "Research plans select a registered task type and analysis flags; they never name Python callables or modules.",
            "All numbers are computed by the existing Financial Calculator, Financial Statement Analyzer and Stock Comparison Skills.",
            "The package never calls an LLM and makes no network requests.",
        ],
    }
