"""Deterministic execution engine for the Financial Research Assistant.

Executes only capabilities registered in ``registry`` through explicit
handlers, reuses the Financial Calculator, Financial Statement Analyzer and
Stock Comparison public APIs, preserves upstream warnings/limitations and
missing data, records evidence and findings, and assembles JSON-safe research
results with completed / partial / failed / needs_input statuses.
"""
from __future__ import annotations

import copy
import json
import pathlib
from typing import Any

from .adapters import CalculatorAdapter, ComparisonAdapter, StatementAdapter
from .evidence import EvidenceRegistry, summarize_sources
from .models import (
    DATA_USAGE_NOTICE,
    DATA_SOURCE_AVAILABLE_STATUSES,
    DISPLAY_CURRENCY,
    DISPLAY_MULTIPLE,
    DISPLAY_NUMBER,
    DISPLAY_PERCENT,
    EXECUTION_STATUSES,
    FINDING_STATUSES,
    FINDING_TYPES,
    FUNDAMENTAL_ANALYSIS_KEYS,
    LICENSING_FIELDS,
    METRIC_STATUSES,
    MODULES,
    RESULT_SLOTS,
    SCHEMA_VERSION,
    SKILL_NAME,
    SKILL_VERSION,
    ResearchAssistantError,
    data_source_is_supplied,
    data_source_status,
    error_from_exception,
    is_finite_number,
)
from .registry import get_capability, get_handler, register_handler
from .report_builder import format_calculation_value, format_difference, format_metric_value
from .validator import assert_json_safe

_FUNDAMENTAL_CATEGORY_METRICS: dict[str, tuple[str, ...]] = {
    "profitability": (
        "revenue", "revenue_growth", "gross_margin", "operating_margin",
        "net_margin", "roa", "roe",
    ),
    "liquidity": ("current_ratio", "quick_ratio", "cash_ratio"),
    "leverage": ("debt_to_equity", "debt_to_assets", "interest_coverage"),
    "cash_flow": ("operating_cash_flow", "free_cash_flow", "cash_flow_growth", "cash_conversion"),
    "efficiency": ("asset_turnover", "receivables_turnover", "inventory_turnover"),
}
_VALUATION_ORDER = (
    "market_cap", "eps", "pe_ratio", "forward_pe", "earnings_yield",
    "pb_ratio", "ps_ratio", "enterprise_value", "ev_ebitda",
)
_HISTORICAL_ORDER = ("cumulative_return", "annualized_return")
_RISK_ORDER = ("annualized_volatility", "max_drawdown", "sharpe_ratio", "beta")

_FSA_RATIO_METRICS: dict[str, tuple[tuple[str, str, str], ...]] = {
    "profitability": (
        ("gross_margin", "profitability", "gross_margin"),
        ("operating_margin", "profitability", "operating_margin"),
        ("net_margin", "profitability", "net_margin"),
        ("roa", "profitability", "roa"),
        ("roe", "profitability", "roe"),
    ),
    "liquidity": (
        ("current_ratio", "liquidity", "current_ratio"),
        ("quick_ratio", "liquidity", "quick_ratio"),
        ("cash_ratio", "liquidity", "cash_ratio"),
    ),
    "leverage": (
        ("debt_to_equity", "solvency", "debt_to_equity"),
        ("debt_to_assets", "solvency", "debt_to_assets"),
        ("equity_multiplier", "solvency", "equity_multiplier"),
        ("interest_coverage", "solvency", "interest_coverage"),
    ),
    "cash_flow": (
        ("operating_cash_flow", "cash_flow", "operating_cash_flow"),
        ("free_cash_flow", "cash_flow", "free_cash_flow"),
        ("ocf_margin", "cash_flow", "ocf_margin"),
        ("fcf_margin", "cash_flow", "fcf_margin"),
        ("cash_conversion", "cash_flow", "cash_conversion"),
        ("fcf_conversion", "cash_flow", "fcf_conversion"),
        ("capex_to_revenue", "cash_flow", "capex_to_revenue"),
        ("capex_to_ocf", "cash_flow", "capex_to_ocf"),
    ),
    "efficiency": (
        ("asset_turnover", "efficiency", "asset_turnover"),
        ("receivables_turnover", "efficiency", "receivables_turnover"),
        ("inventory_turnover", "efficiency", "inventory_turnover"),
    ),
}

_FSA_DISPLAY: dict[str, str] = {}
for _metric, _category, _key in (
    ("gross_margin", "profitability", "gross_margin"),
    ("operating_margin", "profitability", "operating_margin"),
    ("net_margin", "profitability", "net_margin"),
    ("roa", "profitability", "roa"),
    ("roe", "profitability", "roe"),
    ("revenue_growth", "profitability", "revenue_growth"),
    ("ocf_margin", "cash_flow", "ocf_margin"),
    ("fcf_margin", "cash_flow", "fcf_margin"),
    ("cash_conversion", "cash_flow", "cash_conversion"),
    ("fcf_conversion", "cash_flow", "fcf_conversion"),
    ("capex_to_revenue", "cash_flow", "capex_to_revenue"),
):
    _FSA_DISPLAY[_metric] = DISPLAY_PERCENT
for _metric, _category, _key in (
    ("current_ratio", "liquidity", "current_ratio"),
    ("quick_ratio", "liquidity", "quick_ratio"),
    ("cash_ratio", "liquidity", "cash_ratio"),
    ("debt_to_equity", "leverage", "debt_to_equity"),
    ("debt_to_assets", "leverage", "debt_to_assets"),
    ("equity_multiplier", "leverage", "equity_multiplier"),
    ("interest_coverage", "leverage", "interest_coverage"),
    ("capex_to_ocf", "cash_flow", "capex_to_ocf"),
    ("asset_turnover", "efficiency", "asset_turnover"),
    ("receivables_turnover", "efficiency", "receivables_turnover"),
    ("inventory_turnover", "efficiency", "inventory_turnover"),
):
    _FSA_DISPLAY[_metric] = DISPLAY_MULTIPLE
for _metric in ("revenue", "operating_cash_flow", "free_cash_flow"):
    _FSA_DISPLAY[_metric] = DISPLAY_CURRENCY

_METRIC_LABELS: dict[str, str] = {
    "revenue": "Revenue",
    "revenue_growth": "Revenue growth",
    "gross_margin": "Gross margin",
    "operating_margin": "Operating margin",
    "net_margin": "Net profit margin",
    "roa": "Return on assets (ROA)",
    "roe": "Return on equity (ROE)",
    "current_ratio": "Current ratio",
    "quick_ratio": "Quick ratio",
    "cash_ratio": "Cash ratio",
    "debt_to_equity": "Debt-to-equity",
    "debt_to_assets": "Debt-to-assets",
    "equity_multiplier": "Equity multiplier",
    "interest_coverage": "Interest coverage",
    "operating_cash_flow": "Operating cash flow",
    "free_cash_flow": "Free cash flow",
    "ocf_margin": "Operating cash flow margin",
    "fcf_margin": "Free cash flow margin",
    "cash_conversion": "Cash conversion",
    "fcf_conversion": "Free cash flow conversion",
    "capex_to_revenue": "Capital expenditure to revenue",
    "capex_to_ocf": "Capital expenditure to operating cash flow",
    "cash_flow_growth": "Cash flow growth",
    "asset_turnover": "Asset turnover",
    "receivables_turnover": "Receivables turnover",
    "inventory_turnover": "Inventory turnover",
    "market_cap": "Market capitalization",
    "eps": "Basic EPS",
    "pe_ratio": "P/E ratio (annual trailing)",
    "forward_pe": "Forward P/E",
    "earnings_yield": "Earnings yield",
    "pb_ratio": "P/B ratio",
    "ps_ratio": "P/S ratio",
    "enterprise_value": "Enterprise value",
    "ev_ebitda": "EV/EBITDA",
    "cumulative_return": "Cumulative price return",
    "annualized_return": "Annualized return",
    "annualized_volatility": "Annualized volatility",
    "max_drawdown": "Maximum drawdown",
    "sharpe_ratio": "Sharpe ratio",
    "beta": "Beta",
    "correlation": "Correlation",
}

_BASE_LIMITATIONS = [
    "The assistant operates offline on user-supplied data; it does not fetch, verify against or reconcile with live market data, filings APIs or third-party datasets.",
    "Financial calculations are delegated to the Financial Calculator, statement extraction and ratios to the Financial Statement Analyzer and comparisons to Stock Comparison; all upstream limitations remain applicable.",
    "Trailing P/E and other flow-based valuation multiples are annual-period only; TTM figures are not constructed, interim periods are not annualized, and forecasts are never invented.",
    "Historical returns, volatility, maximum drawdown, Sharpe ratio, correlation and beta use local-currency price data (close prices by default, dividends excluded unless adjusted close is explicitly requested) without FX translation.",
    "Enterprise value, EBITDA, incomplete debt handling, accounting standard differences and FX conversions follow Stock Comparison conventions; no accounting standard conversion is performed.",
    "Findings are deterministic evidence-backed statements and factual relative observations, not investment advice, forecasts or recommendations.",
    "Licensing status is only as supplied by the user; unknown licensing remains unknown and users are responsible for ensuring they have the rights to process and share their datasets.",
]

_BASE_ASSUMPTIONS = [
    "All calculations are deterministic Python executed by the existing Skills; no LLM is invoked by the package and no network request is made.",
    "Ratios are stored as decimal fractions (0.10 = 10%) and displayed as percentages or multiples according to each metric's display convention; percentages are never converted implicitly in inputs.",
    "Registered capabilities only are executed; no user-supplied expressions, dynamic imports or shell commands are evaluated.",
    "Research findings are generated from the evidence registry; every supported quantitative finding references validated evidence records with matching values.",
]

_HIGHER_IS_STRENGTH = {
    "roe", "roa", "gross_margin", "operating_margin", "net_margin", "revenue_growth",
    "cash_conversion", "current_ratio", "quick_ratio", "cash_ratio",
    "interest_coverage", "asset_turnover", "receivables_turnover", "inventory_turnover",
}
_LOWER_IS_STRENGTH = {"debt_to_equity", "debt_to_assets"}
_HIGHER_IS_RISK = {"debt_to_equity", "debt_to_assets", "annualized_volatility"}
_LOWER_IS_RISK = {"current_ratio", "quick_ratio", "cash_ratio", "interest_coverage", "max_drawdown"}
_POSITIVE_LEVEL_STRENGTH_METRICS = {
    "roe", "roa", "gross_margin", "operating_margin", "net_margin", "revenue_growth",
    "cash_conversion", "asset_turnover", "receivables_turnover", "inventory_turnover",
}
_COVERAGE_STRENGTH_MINIMUM = {
    "current_ratio": 1.0,
    "quick_ratio": 1.0,
    "cash_ratio": 1.0,
    "interest_coverage": 1.0,
}
_LEVERAGE_STRENGTH_MAXIMUM = {
    "debt_to_equity": 1.0,
    "debt_to_assets": 0.5,
}
_LOWER_IS_RISK_THRESHOLD = {
    "current_ratio": 1.0,
    "quick_ratio": 1.0,
    "cash_ratio": 1.0,
    "interest_coverage": 1.0,
    "max_drawdown": 0.0,
}
_HIGHER_IS_RISK_THRESHOLD = {
    "debt_to_equity": 1.0,
    "debt_to_assets": 0.5,
    "annualized_volatility": 0.0,
}
_MAX_STRENGTH_FINDINGS = 4
_MAX_RISK_FINDINGS = 4


def _relative_advantage_is_supported(metric: str, stronger_value: float, weaker_value: float) -> bool:
    """Return True only when a relative advantage is not economically ambiguous.

    Negative or sub-threshold profitability, growth, coverage and liquidity
    levels are neutral comparative facts, not "Key Strengths". Absolute
    financial strength is never inferred from a peer difference alone.
    """
    if metric in _POSITIVE_LEVEL_STRENGTH_METRICS:
        return stronger_value > 0.0 and weaker_value is not None
    if metric in _COVERAGE_STRENGTH_MINIMUM:
        return stronger_value > _COVERAGE_STRENGTH_MINIMUM[metric]
    if metric in _LEVERAGE_STRENGTH_MAXIMUM:
        return (
            stronger_value >= 0.0
            and weaker_value >= stronger_value
            and stronger_value <= _LEVERAGE_STRENGTH_MAXIMUM[metric]
        )
    return False


def _financial_risk_observation_is_supported(metric: str, riskier_value: float, safer_value: float) -> bool:
    """Return True only when the weaker value crosses a conservative risk level."""
    if metric in _LOWER_IS_RISK_THRESHOLD:
        return riskier_value < _LOWER_IS_RISK_THRESHOLD[metric]
    if metric in _HIGHER_IS_RISK_THRESHOLD:
        return riskier_value > _HIGHER_IS_RISK_THRESHOLD[metric]
    return False


def _display_unit(display: str | None) -> str | None:
    return {
        DISPLAY_PERCENT: "ratio",
        DISPLAY_MULTIPLE: "multiple",
        DISPLAY_NUMBER: "number",
        DISPLAY_CURRENCY: "currency",
    }.get(display or "")


def _entity_label(name: str | None, ticker: str | None) -> str:
    if name and ticker and name != ticker:
        return f"{name} ({ticker})"
    return name or ticker or "the company"


def _dedupe_extend(target: list[Any], items: Any) -> None:
    if not isinstance(items, list):
        return
    for item in items:
        if item not in target:
            target.append(item)


_PER_TICKER_DATA_SOURCE_KEYS = (
    "financial_statements", "market_snapshots", "price_history", "benchmarks",
)


def _data_source_rank(record: dict[str, Any]) -> int:
    """Rank source records so richer availability always wins a merge."""
    status = data_source_status(record)
    if status in DATA_SOURCE_AVAILABLE_STATUSES:
        return 3
    if status == "invalid_input":
        return 2
    if status == "unavailable":
        return 1
    if status == "not_requested":
        return 0
    # Legacy or unknown metadata with no status is informative but unverified.
    return 1 if any(value is not None for value in record.values()) else -1


def _data_source_group(record: dict[str, Any]) -> str:
    status = data_source_status(record)
    if data_source_is_supplied(record):
        return "available"
    if status == "invalid_input":
        return "invalid_input"
    if status == "unavailable":
        return "unavailable"
    if status == "not_requested":
        return "not_requested"
    return "unknown"


def _append_unique(target: list[Any], item: Any) -> None:
    if item not in target:
        target.append(copy.deepcopy(item))


def _conflict_record(path: str, field: str, kept: Any, conflicting: Any) -> dict[str, Any]:
    return {
        "path": path,
        "field": field,
        "kept": copy.deepcopy(kept),
        "conflicting": copy.deepcopy(conflicting),
        "resolution": "higher-availability or first-seen value kept; conflicting value preserved",
    }


def _merge_source_record(
    existing: dict[str, Any],
    incoming: dict[str, Any],
    path: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Merge one ticker's data-source records without downgrading availability."""
    if existing == incoming:
        return copy.deepcopy(existing), []

    existing_group = _data_source_group(existing)
    incoming_group = _data_source_group(incoming)
    existing_status = data_source_status(existing)
    incoming_status = data_source_status(incoming)
    conflicts: list[dict[str, Any]] = []

    # A step that did not request a dataset must never erase or downgrade what
    # an earlier/later step actually supplied or found unavailable/invalid.
    if incoming_group == "not_requested":
        return copy.deepcopy(existing), conflicts
    if existing_group == "not_requested":
        return copy.deepcopy(incoming), conflicts

    existing_rank = _data_source_rank(existing)
    incoming_rank = _data_source_rank(incoming)
    if existing_rank > incoming_rank:
        base, other = copy.deepcopy(existing), incoming
    elif incoming_rank > existing_rank:
        base, other = copy.deepcopy(incoming), existing
    else:
        base, other = copy.deepcopy(existing), incoming

    if existing_group != incoming_group:
        conflicts.append(_conflict_record(path, "status", base.get("status"), other.get("status")))
        _append_unique(base.setdefault("conflicts", []), conflicts[-1])
        return base, conflicts

    # Same availability class: preserve metadata and record genuine conflicts.
    for key, value in other.items():
        if key == "conflicts":
            if isinstance(value, list):
                target_conflicts = base.setdefault("conflicts", [])
                for item in value:
                    if isinstance(item, dict):
                        _append_unique(target_conflicts, item)
            continue
        if key == "status":
            # Same availability class (for example provided vs ok); keep the
            # selected record's status and do not invent a conflict.
            continue
        if key not in base or base[key] is None:
            base[key] = copy.deepcopy(value)
        elif base[key] != value:
            conflict = _conflict_record(path, key, base[key], value)
            conflicts.append(conflict)
            _append_unique(base.setdefault("conflicts", []), conflict)
    if not base.get("conflicts"):
        base.pop("conflicts", None)
    return base, conflicts


def _merge_data_sources(target: dict[str, Any], incoming: Any) -> list[dict[str, Any]]:
    """Merge data-source metadata deterministically and return conflicts.

    Available records are never downgraded to ``not_requested``. Missing
    metadata fields from another record are preserved, same-field conflicts are
    kept in a ``conflicts`` log and returned for warning emission, and
    conflicts are never silently discarded.
    """
    conflicts: list[dict[str, Any]] = []
    if not isinstance(incoming, dict):
        return conflicts
    for key, value in incoming.items():
        if key == "fx_rates":
            if not isinstance(value, list):
                continue
            target_rates = target.setdefault("fx_rates", [])
            for item in value:
                if not isinstance(item, dict):
                    continue
                duplicate = next(
                    (
                        existing for existing in target_rates
                        if isinstance(existing, dict)
                        and existing.get("source_currency") == item.get("source_currency")
                        and existing.get("target_currency") == item.get("target_currency")
                        and existing.get("rate_date") == item.get("rate_date")
                    ),
                    None,
                )
                if duplicate is not None and duplicate.get("rate") != item.get("rate"):
                    conflict = _conflict_record(
                        "fx_rates",
                        "rate",
                        duplicate.get("rate"),
                        item.get("rate"),
                    )
                    conflicts.append(conflict)
                    _append_unique(target.setdefault("conflicts", []), conflict)
                elif item not in target_rates:
                    target_rates.append(copy.deepcopy(item))
            continue

        is_per_ticker = key in _PER_TICKER_DATA_SOURCE_KEYS or (
            isinstance(value, dict)
            and value
            and all(isinstance(inner, dict) for inner in value.values())
        )
        if is_per_ticker and isinstance(value, dict):
            target_section = target.get(key)
            if not isinstance(target_section, dict):
                target_section = {}
                target[key] = target_section
            for ticker, record in value.items():
                if not isinstance(record, dict):
                    continue
                existing = target_section.get(ticker)
                if not isinstance(existing, dict):
                    target_section[ticker] = copy.deepcopy(record)
                    continue
                merged, record_conflicts = _merge_source_record(
                    existing, record, f"{key}.{ticker}",
                )
                target_section[ticker] = merged
                for conflict in record_conflicts:
                    if conflict not in conflicts:
                        conflicts.append(conflict)
            continue

        if isinstance(value, dict) and isinstance(target.get(key), dict):
            for inner_key, inner_value in value.items():
                if inner_key not in target[key] or target[key][inner_key] in (None, {}, []):
                    target[key][inner_key] = copy.deepcopy(inner_value)
                elif target[key][inner_key] != inner_value:
                    conflict = _conflict_record(
                        f"{key}.{inner_key}", "value", target[key][inner_key], inner_value,
                    )
                    conflicts.append(conflict)
                    _append_unique(target.setdefault("conflicts", []), conflict)
        elif isinstance(value, list) and isinstance(target.get(key), list):
            for item in value:
                _append_unique(target[key], item)
        else:
            if key not in target or target[key] in (None, {}, []):
                target[key] = copy.deepcopy(value)
            elif target[key] != value:
                conflict = _conflict_record(key, "value", target[key], value)
                conflicts.append(conflict)
                _append_unique(target.setdefault("conflicts", []), conflict)
    return conflicts


def _data_source_conflict_warning(conflict: dict[str, Any]) -> str:
    def _render(value: Any) -> str:
        try:
            return json.dumps(value, ensure_ascii=False, sort_keys=True)
        except (TypeError, ValueError):
            return repr(value)

    return (
        f"[data_sources] Source metadata conflict at {conflict.get('path')}.{conflict.get('field')}: "
        f"kept {_render(conflict.get('kept'))}; conflicting {_render(conflict.get('conflicting'))} "
        "was preserved in the conflict log and not silently discarded."
    )


def _normalize_licensing_records(records: Any) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    if not isinstance(records, list):
        return normalized
    for entry in records:
        if not isinstance(entry, dict):
            continue
        has_any = any(entry.get(field) is not None for field in LICENSING_FIELDS)
        record: dict[str, Any] = {
            "scope": entry.get("scope") or "user_supplied",
            "ticker": entry.get("ticker"),
            "status": "provided" if has_any else "unknown",
            "licensing_source": "user_supplied",
        }
        for field in LICENSING_FIELDS:
            record[field] = entry.get(field)
        normalized.append(record)
    return normalized


def _merge_licensing(target: dict[str, Any], incoming: Any) -> None:
    if not isinstance(incoming, dict):
        return
    notice = incoming.get("notice")
    if isinstance(notice, str) and notice.strip():
        target["notice"] = target.get("notice") or notice
    for record in incoming.get("metadata") or []:
        if isinstance(record, dict) and record not in target["metadata"]:
            target["metadata"].append(copy.deepcopy(record))


def _error(code: str, message: str, *, details: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "type": "ExecutionError",
        "code": code,
        "message": message,
        "hint": None,
        "details": details or {},
    }


class ExecutionContext:
    """Shared state for one execution: evidence, findings and accumulated metadata."""

    def __init__(
        self,
        *,
        plan: dict[str, Any],
        compiled: dict[str, Any],
        calculator: CalculatorAdapter,
        statements: StatementAdapter,
        comparison: ComparisonAdapter,
    ) -> None:
        self.plan = plan
        self.compiled = compiled
        self.calculator = calculator
        self.statements = statements
        self.comparison = comparison
        self.registry = EvidenceRegistry()
        self.warnings: list[str] = []
        self.limitations: list[str] = []
        self.missing_data: list[dict[str, Any]] = []
        self.missing_inputs: list[str] = []
        self.input_issues: list[dict[str, Any]] = []
        self.errors: list[dict[str, Any]] = []
        self.assumptions: list[str] = []
        self.upstream_validation: list[dict[str, Any]] = []
        self.data_sources: dict[str, Any] = {}
        self.results: dict[str, Any] = {slot: None for slot in RESULT_SLOTS}
        self.module_statuses: dict[str, dict[str, Any]] = {}
        self.licensing: dict[str, Any] = {"notice": DATA_USAGE_NOTICE, "metadata": []}
        self.company_summaries: dict[str, dict[str, Any]] = {}
        self._labels: dict[str, str] = {}

    @property
    def task_type(self) -> str:
        return str(self.plan.get("task_type") or self.compiled.get("task_type") or "")

    def metric_label(self, metric: str, fallback: str | None = None) -> str:
        if metric in self._labels:
            return self._labels[metric]
        label = fallback or _METRIC_LABELS.get(metric)
        if label is None:
            try:
                spec = self.comparison.describe_metric(metric)
                label = spec.get("label") or metric
            except Exception:
                label = metric
        self._labels[metric] = label
        return label

    def add_warning(self, message: str) -> None:
        if isinstance(message, str) and message.strip() and message not in self.warnings:
            self.warnings.append(message.strip())

    def add_limitation(self, message: str) -> None:
        if isinstance(message, str) and message.strip() and message not in self.limitations:
            self.limitations.append(message.strip())

    def add_missing_data(self, records: Any) -> None:
        if not isinstance(records, list):
            return
        for record in records:
            if isinstance(record, dict):
                if record not in self.missing_data:
                    self.missing_data.append(copy.deepcopy(record))

    def add_company_summaries(self, summaries: Any) -> None:
        if not isinstance(summaries, list):
            return
        for item in summaries:
            if not isinstance(item, dict):
                continue
            ticker = item.get("ticker")
            if not isinstance(ticker, str) or not ticker:
                continue
            existing = self.company_summaries.get(ticker)
            if existing is None:
                self.company_summaries[ticker] = copy.deepcopy(item)
                continue
            for key, value in item.items():
                if key == "data_available" and isinstance(value, dict):
                    if not isinstance(existing.get("data_available"), dict):
                        existing["data_available"] = {}
                    avail = existing["data_available"]
                    for inner_key, inner_value in value.items():
                        if isinstance(inner_value, bool):
                            avail[inner_key] = bool(avail.get(inner_key)) or inner_value
                        elif avail.get(inner_key) is None and inner_value is not None:
                            avail[inner_key] = copy.deepcopy(inner_value)
                elif existing.get(key) in (None, "", "unknown", []) and value not in (None, "", "unknown"):
                    existing[key] = copy.deepcopy(value)

    def merge_outcome(self, outcome: dict[str, Any]) -> dict[str, Any]:
        """Merge a handler outcome into the shared context and return its step record."""
        modules_out = outcome.get("modules") or {}
        for module_name, module_state in modules_out.items():
            if not isinstance(module_state, dict):
                continue
            self.module_statuses[module_name] = {
                "status": module_state.get("status", "skipped"),
                "reason": module_state.get("reason"),
                "missing_inputs": list(module_state.get("missing_inputs") or []),
            }
        for module_name, payload in (outcome.get("results") or {}).items():
            if payload is not None:
                self.results[module_name] = copy.deepcopy(payload)
        for item in outcome.get("warnings") or []:
            self.add_warning(item)
        for item in outcome.get("limitations") or []:
            self.add_limitation(item)
        for item in outcome.get("assumptions") or []:
            if isinstance(item, str) and item not in self.assumptions:
                self.assumptions.append(item)
        self.add_missing_data(outcome.get("missing_data"))
        _dedupe_extend(self.missing_inputs, outcome.get("missing_inputs"))
        for issue_record in outcome.get("input_issues") or []:
            if isinstance(issue_record, dict) and not any(
                existing.get("field") == issue_record.get("field") and existing.get("code") == issue_record.get("code")
                for existing in self.input_issues
            ):
                self.input_issues.append(copy.deepcopy(issue_record))
        for err in outcome.get("errors") or []:
            if isinstance(err, dict) and err not in self.errors:
                self.errors.append(copy.deepcopy(err))
        for item in outcome.get("upstream_validation") or []:
            if isinstance(item, dict) and item not in self.upstream_validation:
                self.upstream_validation.append(copy.deepcopy(item))
        for conflict in _merge_data_sources(self.data_sources, outcome.get("data_sources")):
            self.add_warning(_data_source_conflict_warning(conflict))
        self.add_company_summaries(outcome.get("company_summaries"))
        if isinstance(outcome.get("licensing"), dict):
            _merge_licensing(self.licensing, outcome["licensing"])
        return {
            "status": outcome.get("status", "failed"),
            "reason": outcome.get("reason"),
            "modules": {
                name: {
                    "status": state.get("status"),
                    "reason": state.get("reason"),
                    "missing_inputs": list(state.get("missing_inputs") or []),
                }
                for name, state in modules_out.items()
                if isinstance(state, dict)
            },
        }


def _module_missing_reason(missing_inputs: list[str]) -> str:
    return "Missing required input(s): " + ", ".join(missing_inputs) + "."


def _empty_outcome(status: str = "completed") -> dict[str, Any]:
    return {
        "status": status,
        "reason": None,
        "modules": {},
        "results": {},
        "warnings": [],
        "limitations": [],
        "missing_data": [],
        "missing_inputs": [],
        "input_issues": [],
        "errors": [],
        "assumptions": [],
        "data_sources": {},
        "upstream_validation": [],
        "company_summaries": [],
        "licensing": None,
    }


# ============================================================================
# Handler: calculate_financial_metric
# ============================================================================

def _flatten_numeric_outputs(value: Any, prefix: str = "") -> list[tuple[str, float]]:
    flattened: list[tuple[str, float]] = []
    if isinstance(value, dict):
        for key, item in value.items():
            name = f"{prefix}.{key}" if prefix else str(key)
            flattened.extend(_flatten_numeric_outputs(item, name))
    elif isinstance(value, list):
        return []
    elif is_finite_number(value):
        flattened.append((prefix or "value", float(value)))
    return flattened


def _run_financial_calculation(ctx: ExecutionContext, plan: dict[str, Any], step: dict[str, Any]) -> dict[str, Any]:
    outcome = _empty_outcome()
    step_modules = step.get("modules") or []
    module_spec = step_modules[0] if step_modules else {"module": "financial_calculation", "missing_inputs": []}
    missing = list(module_spec.get("missing_inputs") or [])
    if missing:
        outcome["status"] = "needs_input"
        outcome["reason"] = _module_missing_reason(missing)
        outcome["modules"] = {
            "financial_calculation": {
                "status": "skipped",
                "reason": outcome["reason"],
                "missing_inputs": missing,
            }
        }
        outcome["missing_inputs"] = missing
        return outcome

    calculation = plan.get("calculation")
    inputs = plan.get("inputs")
    rate_unit = plan.get("rate_unit")
    try:
        envelope = ctx.calculator.calculate(calculation, inputs, rate_unit)
    except Exception as exc:
        err = error_from_exception(exc, context={"capability": "calculate_financial_metric", "calculation": calculation})
        outcome["status"] = "failed"
        outcome["reason"] = err["message"]
        outcome["errors"] = [err]
        outcome["modules"] = {
            "financial_calculation": {"status": "failed", "reason": err["message"], "missing_inputs": []}
        }
        return outcome

    spec = ctx.calculator.describe(calculation)
    units = envelope.get("units") if isinstance(envelope.get("units"), dict) else {}
    result_payload = envelope.get("result") if isinstance(envelope.get("result"), dict) else {}
    flattened = _flatten_numeric_outputs(result_payload)
    source = {
        "type": "calculation_inputs",
        "input_type": "plan_inputs",
        "document": None,
        "file_format": None,
        "sha256": None,
        "source_name": "user_supplied_research_plan",
        "pages": [],
        "sheets": [],
        "source_types": ["calculation_inputs"],
        "observation_date": None,
    }
    evidence_records: dict[str, dict[str, Any]] = {}
    for output_name, output_value in flattened:
        top_key = output_name.split(".", 1)[0]
        unit = units.get(output_name) or (units.get(top_key) if isinstance(units.get(top_key), str) else None)
        record = ctx.registry.add_evidence(
            type="calculated_metric",
            metric=output_name,
            label=output_name,
            value=output_value,
            unit=unit,
            display=None,
            company=None,
            company_name=None,
            status="computed",
            period=None,
            formula=envelope.get("formula"),
            method=f"financial_calculator.{calculation}",
            calculator=calculation,
            inputs=copy.deepcopy(envelope.get("inputs") or {}),
            input_fields=[],
            assumptions=list(envelope.get("assumptions") or []),
            limitations=[],
            sources=[],
            source=source,
            extra={"category": "calculation"},
        )
        evidence_records[output_name] = record

    primary_name = spec.get("primary_output")
    primary_record = evidence_records.get(primary_name) if isinstance(primary_name, str) else None
    if primary_record is None and flattened:
        first_name, _ = flattened[0]
        primary_name = first_name
        primary_record = evidence_records.get(first_name)
    if primary_record is not None:
        value_text = format_calculation_value(primary_record["value"], primary_record.get("unit"))
        statement = (
            f"Financial Calculator '{calculation}' produced {primary_name} = {value_text} "
            "from the supplied inputs."
        )
        references = [{
            "evidence_id": primary_record["evidence_id"],
            "metric": primary_record["metric"],
            "value": primary_record["value"],
        }]
        ctx.registry.add_finding(
            type="calculation",
            status="supported",
            statement=statement,
            companies=[],
            metric=primary_name,
            period=None,
            evidence_ids=[primary_record["evidence_id"]],
            references=references,
            limitations=[],
            basis="financial_calculator",
        )
    else:
        outcome["warnings"].append(
            f"Calculation '{calculation}' returned no numeric outputs; the envelope is preserved without a numeric finding."
        )

    outcome["status"] = "completed"
    outcome["modules"] = {
        "financial_calculation": {"status": "completed", "reason": None, "missing_inputs": []}
    }
    outcome["results"] = {"financial_calculation": envelope}
    outcome["data_sources"] = {
        "calculation_inputs": {
            "type": "user_supplied_plan_inputs",
            "calculation": calculation,
            "rate_unit": envelope.get("inputs", {}).get("rate_unit_applied", "decimal"),
        }
    }
    outcome["assumptions"] = list(envelope.get("assumptions") or [])
    outcome["missing_inputs"] = []
    return outcome


# ============================================================================
# Handler: analyze_financial_statements (single company via FSA)
# ============================================================================

def _fsa_missing_reason(analysis: dict[str, Any], statement: str, field: str, period: str, fallback: str) -> str:
    for item in analysis.get("missing_data") or []:
        if (
            isinstance(item, dict)
            and item.get("statement") == statement
            and item.get("field") == field
            and item.get("period") == period
        ):
            reason = item.get("reason")
            if isinstance(reason, str) and reason.strip():
                return reason
    return fallback


def _register_fsa_evidence(
    ctx: ExecutionContext,
    *,
    analysis: dict[str, Any],
    source_meta: dict[str, Any],
    ticker: str,
    company_name: str | None,
    reporting_currency: str | None,
    period: str,
    metric: str,
    label: str,
    display: str,
    status: str,
    value: float | None,
    reason: str | None,
    formula: str | None,
    method: str,
    calculator: str | None,
    basis: str | None,
    convention: str | None,
    inputs: dict[str, Any],
    input_fields: list[str],
    periods_used: list[str],
    assumptions: list[str],
    extra: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], str | None]:
    unit = _display_unit(display)
    currency = reporting_currency if display == DISPLAY_CURRENCY else None
    raw_sources = ctx.statements.provenance_sources(analysis, input_fields, periods_used)
    sources = copy.deepcopy(raw_sources)
    summary_input_sources = copy.deepcopy(raw_sources)
    if source_meta.get("type") == "normalized_payload":
        for item in sources:
            item["document"] = None
        for item in summary_input_sources:
            item["document"] = None
    source_summary = summarize_sources(
        summary_input_sources,
        default_type="financial_statement",
        document=source_meta.get("file_name"),
        input_type=source_meta.get("type"),
        file_format=source_meta.get("file_format"),
        sha256=source_meta.get("sha256"),
    )
    record = ctx.registry.add_evidence(
        type="financial_metric",
        metric=metric,
        label=label,
        company=ticker,
        company_name=company_name,
        value=value,
        unit=unit,
        display=display,
        currency=currency,
        period=period,
        periods_used=periods_used,
        status=status,
        reason=reason,
        formula=formula,
        method=method,
        calculator=calculator,
        basis=basis,
        convention=convention,
        inputs=inputs,
        input_fields=input_fields,
        assumptions=assumptions,
        limitations=[],
        sources=sources,
        source=source_summary,
        extra={"category": extra.pop("category") if extra and "category" in extra else "financial", **(extra or {})},
    )
    return record, currency


def _fsa_company_analysis_outcome(
    ctx: ExecutionContext,
    plan: dict[str, Any],
    step: dict[str, Any],
) -> dict[str, Any]:
    outcome = _empty_outcome()
    step_modules = step.get("modules") or []
    module_spec = step_modules[0] if step_modules else {"module": "financial_analysis", "missing_inputs": []}
    missing = list(module_spec.get("missing_inputs") or [])
    if missing:
        outcome["status"] = "needs_input"
        outcome["reason"] = _module_missing_reason(missing)
        outcome["modules"] = {
            "financial_analysis": {"status": "skipped", "reason": outcome["reason"], "missing_inputs": missing}
        }
        outcome["missing_inputs"] = missing
        return outcome

    companies = plan.get("companies") or []
    company = companies[0] if companies else {}
    ticker = company.get("ticker")
    source = company.get("financial_report")
    listing_market = company.get("market")
    try:
        loaded = ctx.statements.analyze(
            ticker,
            source,
            company_name=company.get("name"),
            listing_market=listing_market,
        )
    except Exception as exc:
        err = error_from_exception(exc, context={"capability": "analyze_financial_statements", "ticker": ticker})
        outcome["status"] = "failed"
        outcome["reason"] = err["message"]
        outcome["errors"] = [err]
        outcome["modules"] = {
            "financial_analysis": {"status": "failed", "reason": err["message"], "missing_inputs": []}
        }
        return outcome

    analysis = loaded["analysis"]
    source_meta = loaded["source"]
    company_info = analysis.get("company") or {}
    reporting_currency = company_info.get("reporting_currency")
    resolved_name = company_info.get("name") or company.get("name") or ticker
    analysis_periods = analysis.get("periods") or []
    period_ids = [str(item.get("id")) for item in analysis_periods if isinstance(item, dict) and item.get("id")]

    requested_period = plan.get("period")
    if requested_period is not None:
        if requested_period not in period_ids:
            err = _error(
                "period_not_found",
                f"Reporting period '{requested_period}' is not available for {ticker}; available periods: {', '.join(period_ids) or '(none)'}.",
                details={"ticker": ticker, "period": requested_period, "available_periods": period_ids},
            )
            outcome["status"] = "failed"
            outcome["reason"] = err["message"]
            outcome["errors"] = [err]
            outcome["modules"] = {
                "financial_analysis": {"status": "failed", "reason": err["message"], "missing_inputs": []}
            }
            return outcome
        period = requested_period
    elif period_ids:
        period = period_ids[0]
    else:
        err = _error("no_reporting_period", f"No reporting period is available in the analysis result for {ticker}.")
        outcome["status"] = "failed"
        outcome["reason"] = err["message"]
        outcome["errors"] = [err]
        outcome["modules"] = {
            "financial_analysis": {"status": "failed", "reason": err["message"], "missing_inputs": []}
        }
        return outcome

    analysis_flags = plan.get("analysis") or {}
    selected_categories = [key for key in FUNDAMENTAL_ANALYSIS_KEYS if analysis_flags.get(key) is True]
    period_ratio_block = ((analysis.get("ratios") or {}).get(period) or {})

    def register_and_find(
        *,
        metric: str,
        label: str,
        display: str,
        status: str,
        value: float | None,
        reason: str | None,
        formula: str | None,
        method: str,
        calculator: str | None,
        basis: str | None,
        convention: str | None,
        inputs: dict[str, Any],
        input_fields: list[str],
        periods_used: list[str],
        assumptions: list[str],
        extra: dict[str, Any] | None = None,
    ) -> None:
        if status not in METRIC_STATUSES:
            status = "skipped"
        if status == "computed" and not is_finite_number(value):
            status = "skipped"
            value = None
            reason = "Metric value is unavailable or not finite."
        if status != "computed":
            value = None if value is None else value
            reason = reason or "Metric was not computed."
        record, _ = _register_fsa_evidence(
            ctx,
            analysis=analysis,
            source_meta=source_meta,
            ticker=ticker,
            company_name=resolved_name,
            reporting_currency=reporting_currency,
            period=period,
            metric=metric,
            label=label,
            display=display,
            status=status,
            value=value,
            reason=reason,
            formula=formula,
            method=method,
            calculator=calculator,
            basis=basis,
            convention=convention,
            inputs=inputs,
            input_fields=input_fields,
            periods_used=periods_used,
            assumptions=assumptions,
            extra=extra,
        )
        entity = _entity_label(resolved_name, ticker)
        if status == "computed":
            formatted = format_metric_value(record["value"], display, record.get("unit"), record.get("currency"))
            if method == "calculator" and calculator:
                method_note = f" (Financial Calculator {calculator})"
            elif "trends.growth" in method:
                method_note = " (Financial Statement Analyzer growth trend)"
            elif "normalized" in method:
                method_note = " (Financial Statement Analyzer normalized statement)"
            else:
                method_note = ""
            statement = f"{label} for {entity} in {period} was {formatted}{method_note}."
            ctx.registry.add_finding(
                type="metric",
                status="supported",
                statement=statement,
                companies=[ticker],
                metric=metric,
                period=period,
                evidence_ids=[record["evidence_id"]],
                references=[{
                    "evidence_id": record["evidence_id"],
                    "company": ticker,
                    "metric": metric,
                    "value": record["value"],
                    "period": period,
                }],
                limitations=list(record.get("limitations") or []),
                basis="financial_statement_analyzer",
            )
        else:
            ctx.registry.add_finding(
                type="limitation",
                status="limited",
                statement=f"{label} for {entity} in {period} was not computed (status: {status}): {reason}",
                companies=[ticker],
                metric=metric,
                period=period,
                evidence_ids=[record["evidence_id"]],
                references=[],
                limitations=[],
                basis="financial_statement_analyzer",
            )

    # ------------------------------------------------------------------ metrics
    for category in selected_categories:
        if category == "profitability":
            # Revenue level from the normalized statement
            located = ctx.statements.find_field(analysis, "revenue")
            revenue_value: float | None = None
            revenue_reason: str | None = None
            if located is not None:
                _, revenue_field = located
                raw_value = (revenue_field.get("values") or {}).get(period)
                if is_finite_number(raw_value):
                    revenue_value = float(raw_value)
                else:
                    revenue_reason = _fsa_missing_reason(
                        analysis, "income_statement", "revenue", period,
                        f"Revenue is unavailable for {period} in the normalized income statement.",
                    )
            else:
                revenue_reason = _fsa_missing_reason(
                    analysis, "income_statement", "revenue", period,
                    f"Revenue is unavailable for {period} in the normalized income statement.",
                )
            register_and_find(
                metric="revenue",
                label="Revenue",
                display=DISPLAY_CURRENCY,
                status="computed" if revenue_value is not None else "skipped",
                value=revenue_value,
                reason=revenue_reason,
                formula=None,
                method="financial_statement_analyzer.normalized_statement",
                calculator=None,
                basis=None,
                convention=None,
                inputs={"revenue": revenue_value} if revenue_value is not None else {},
                input_fields=["revenue"],
                periods_used=[period],
                assumptions=[],
                extra={"category": category},
            )
            # Revenue growth from the analyzer's year-over-year trend
            growth_entries = ((analysis.get("trends") or {}).get("growth") or {}).get("revenue") or []
            trend = next(
                (item for item in growth_entries if isinstance(item, dict) and item.get("period") == period),
                None,
            )
            prior_period = trend.get("prior_period") if isinstance(trend, dict) else None
            growth_periods = [item for item in (period, prior_period) if isinstance(item, str) and item]
            if (
                isinstance(trend, dict)
                and trend.get("status") == "computed"
                and is_finite_number(trend.get("growth_rate"))
            ):
                growth_status = "computed"
                growth_value: float | None = float(trend["growth_rate"])
                growth_reason = None
                growth_inputs = {
                    "current_value": trend.get("current_value"),
                    "prior_value": trend.get("prior_value"),
                }
            else:
                trend_status = trend.get("status") if isinstance(trend, dict) else None
                growth_status = trend_status if trend_status in ("skipped", "not_comparable", "incomplete", "invalid_input") else "skipped"
                growth_value = None
                growth_reason = (
                    (trend.get("reason") if isinstance(trend, dict) else None)
                    or f"Revenue growth is unavailable for {period} (no prior comparable reporting period)."
                )
                growth_inputs = {}
            register_and_find(
                metric="revenue_growth",
                label="Revenue growth",
                display=DISPLAY_PERCENT,
                status=growth_status,
                value=growth_value,
                reason=growth_reason,
                formula=None,
                method="financial_statement_analyzer.trends.growth",
                calculator=None,
                basis=None,
                convention=None,
                inputs=growth_inputs,
                input_fields=["revenue"],
                periods_used=growth_periods or [period],
                assumptions=[],
                extra={"category": category},
            )

        for metric, fsa_category, fsa_key in _FSA_RATIO_METRICS.get(category, ()):
            display = _FSA_DISPLAY.get(metric, DISPLAY_NUMBER)
            label = ctx.metric_label(metric, _METRIC_LABELS.get(metric, metric))
            entry = ((period_ratio_block.get(fsa_category) or {}).get(fsa_key))
            if not isinstance(entry, dict):
                register_and_find(
                    metric=metric,
                    label=label,
                    display=display,
                    status="skipped",
                    value=None,
                    reason=f"Ratio '{fsa_key}' is unavailable for {period}.",
                    formula=None,
                    method="direct",
                    calculator=None,
                    basis=None,
                    convention=None,
                    inputs={},
                    input_fields=[],
                    periods_used=[period],
                    assumptions=[],
                    extra={"category": category},
                )
                continue
            entry_status = entry.get("status")
            if entry_status not in METRIC_STATUSES:
                entry_status = "computed" if is_finite_number(entry.get("value")) else "skipped"
            raw_value = entry.get("value") if entry_status == "computed" else None
            if entry_status == "computed" and not is_finite_number(raw_value):
                entry_status = "skipped"
                raw_value = None
            reason = entry.get("reason") if entry_status != "computed" else None
            input_fields = [str(f) for f in (entry.get("input_fields") or [])]
            periods_used = [str(p) for p in (entry.get("periods_used") or [period])]
            inputs = copy.deepcopy(entry.get("inputs") or {})
            assumptions = [str(a) for a in (entry.get("calculator_assumptions") or [])]
            extra_fields: dict[str, Any] = {"category": category}
            if metric in ("debt_to_equity", "debt_to_assets") and entry_status == "computed":
                incomplete, missing_components = ctx.statements.field_incomplete(analysis, "total_debt")
                if incomplete:
                    entry_status = "incomplete"
                    missing_text = ", ".join(missing_components) or "unspecified component(s)"
                    reason = (
                        f"Total debt for {period} is incomplete (derived from reported components only; "
                        f"missing: {missing_text}); this ratio uses partial debt data and is not treated as fully verified."
                    )
                    extra_fields["incomplete_input"] = "total_debt"
                    extra_fields["missing_components"] = list(missing_components)
            register_and_find(
                metric=metric,
                label=label,
                display=entry.get("display") or display,
                status=entry_status,
                value=raw_value,
                reason=reason,
                formula=entry.get("formula"),
                method=entry.get("method") or ("calculator" if entry.get("calculator") else "direct"),
                calculator=entry.get("calculator"),
                basis=entry.get("basis"),
                convention=entry.get("convention"),
                inputs=inputs,
                input_fields=input_fields,
                periods_used=periods_used,
                assumptions=assumptions,
                extra=extra_fields,
            )

    # ------------------------------------------------------------------ metadata
    fsa_warnings = [f"[{ticker}] {item}" for item in (analysis.get("warnings") or []) if isinstance(item, str)]
    fsa_limitations = [f"[{ticker}] {item}" for item in (analysis.get("limitations") or []) if isinstance(item, str)]
    fsa_missing = []
    for item in analysis.get("missing_data") or []:
        if isinstance(item, dict):
            record = copy.deepcopy(item)
            record.setdefault("ticker", ticker)
            record.setdefault("upstream", "financial_statement_analyzer")
            fsa_missing.append(record)
    validation = analysis.get("validation") or {}
    summary = validation.get("summary") if isinstance(validation.get("summary"), dict) else {}
    failed_checks = [
        copy.deepcopy(check)
        for check in (validation.get("checks") or [])
        if isinstance(check, dict) and check.get("status") == "fail"
    ]
    if summary.get("fail"):
        fsa_warnings.append(
            f"[{ticker}] Financial Statement Analyzer validation reported {summary.get('fail')} failed check(s); "
            "inspect upstream validation details."
        )
    upstream_entry = {
        "skill": "financial-statement-analyzer",
        "scope": "company_analysis",
        "ticker": ticker,
        "summary": copy.deepcopy(summary),
        "failed_checks": failed_checks,
    }
    if failed_checks:
        for check in failed_checks:
            fsa_warnings.append(
                f"[{ticker}] Validation check '{check.get('check')}' failed for {check.get('period') or 'period unavailable'}: {check.get('message')}"
            )

    period_meta = next(
        (item for item in analysis_periods if isinstance(item, dict) and item.get("id") == period),
        {},
    )
    module_result = {
        "module": "financial_statement_analysis",
        "status": "computed",
        "selected_period": period,
        "period_metadata": copy.deepcopy(period_meta),
        "categories": selected_categories,
        "reporting_currency": reporting_currency,
        "accounting_standard": company_info.get("accounting_standard"),
        "companies": {ticker: analysis},
    }
    outcome["status"] = "completed"
    outcome["modules"] = {
        "financial_analysis": {"status": "completed", "reason": None, "missing_inputs": []}
    }
    outcome["results"] = {"financial_analysis": module_result}
    outcome["warnings"] = fsa_warnings
    outcome["limitations"] = fsa_limitations
    outcome["missing_data"] = fsa_missing
    outcome["upstream_validation"] = [upstream_entry]
    outcome["data_sources"] = {"financial_statements": {ticker: copy.deepcopy(source_meta)}}
    outcome["company_summaries"] = [{
        "ticker": ticker,
        "original_ticker": company.get("original_ticker") or ticker,
        "name": resolved_name,
        "market": company.get("market") or company_info.get("listing_market"),
        "listing_market": company_info.get("listing_market"),
        "share_class": None,
        "accounting_standard": company_info.get("accounting_standard") or "unknown",
        "reporting_currency": reporting_currency,
        "reporting_currency_name": company_info.get("reporting_currency_name"),
        "reporting_unit": company_info.get("reporting_unit"),
        "fiscal_year_end": company_info.get("fiscal_year_end"),
        "periods": period_ids,
        "data_available": {
            "financial_statements": True,
            "market_snapshot": False,
            "price_history": False,
            "benchmark": False,
            "price_source": None,
        },
    }]
    return outcome


# ============================================================================
# Shared evidence helpers for Stock Comparison results
# ============================================================================

def _register_sc_metric_evidence(
    ctx: ExecutionContext,
    *,
    ticker: str,
    company_name: str | None,
    metric: str,
    entry: Any,
    metric_type: str,
    category: str,
    default_display: str,
    period: str | None,
    fallback_currency: str | None,
    source_meta: dict[str, Any] | None,
    source_default_type: str,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if not isinstance(entry, dict):
        entry = {
            "status": "skipped",
            "value": None,
            "reason": "Metric entry is unavailable in the Stock Comparison result.",
        }
    status = entry.get("status")
    if status not in METRIC_STATUSES:
        status = "computed" if is_finite_number(entry.get("value")) else "skipped"
    value = entry.get("value") if status == "computed" and is_finite_number(entry.get("value")) else None
    if status == "computed" and value is None:
        status = "skipped"
    reason = entry.get("reason") if status != "computed" else None
    display = entry.get("display") or default_display
    unit = entry.get("unit") or _display_unit(display)
    currency = entry.get("currency")
    if not currency and (display == DISPLAY_CURRENCY or unit == "currency"):
        currency = fallback_currency
    label = entry.get("label") or ctx.metric_label(metric)
    raw_sources = entry.get("sources") if isinstance(entry.get("sources"), list) else []
    sources = copy.deepcopy(raw_sources)
    meta = source_meta or {}
    document = meta.get("file_name")
    if not document:
        for item in raw_sources:
            if isinstance(item, dict) and item.get("file_name"):
                document = item.get("file_name")
                break
    source = summarize_sources(
        raw_sources,
        default_type=source_default_type,
        document=document,
        input_type=meta.get("type"),
        file_format=meta.get("file_format") or meta.get("format") or meta.get("file_format"),
        sha256=meta.get("sha256"),
        observation_date=(extra or {}).get("observation_date") if extra else None,
    )
    if not source.get("source_name"):
        for key in ("source", "source_name"):
            if isinstance(meta.get(key), str) and meta.get(key):
                source["source_name"] = meta.get(key)
                break
    evidence_extra = {"category": category}
    for key, val in (extra or {}).items():
        if key not in ("observation_date",):
            evidence_extra.setdefault(key, val)
    if extra and "observation_date" in extra:
        evidence_extra["observation_date"] = extra["observation_date"]
    if status != "computed":
        for metadata_key in ("provisional_value", "incomplete_input", "missing_components"):
            if metadata_key in entry and entry[metadata_key] is not None:
                evidence_extra.setdefault(metadata_key, copy.deepcopy(entry[metadata_key]))
    return ctx.registry.add_evidence(
        type=metric_type,
        metric=metric,
        label=label,
        company=ticker,
        company_name=company_name,
        value=value if status == "computed" else None,
        unit=unit,
        display=display,
        currency=currency,
        period=period,
        periods_used=entry.get("periods_used") or ([period] if period else []),
        status=status,
        reason=reason,
        formula=entry.get("formula"),
        method=entry.get("method"),
        calculator=entry.get("calculator"),
        basis=entry.get("basis"),
        convention=entry.get("convention"),
        inputs=entry.get("inputs") if isinstance(entry.get("inputs"), dict) else {},
        input_fields=entry.get("input_fields") if isinstance(entry.get("input_fields"), list) else [],
        assumptions=entry.get("assumptions") if isinstance(entry.get("assumptions"), list) else [],
        limitations=entry.get("limitations") if isinstance(entry.get("limitations"), list) else [],
        sources=sources,
        source=source,
        extra=evidence_extra,
    )


def _register_comparison_finding(
    ctx: ExecutionContext,
    *,
    row: dict[str, Any] | None,
    metric: str,
    companies: list[str],
    evidence_by_company: dict[str, dict[str, Any]],
) -> None:
    """Create a supported comparison finding or a limited limitation finding."""
    if not isinstance(row, dict):
        row = {
            "status": "skipped",
            "reason": "Comparison row is unavailable in the Stock Comparison result.",
        }
    label = row.get("label") or ctx.metric_label(metric)
    display = row.get("display")
    unit = row.get("unit")
    caveats = [str(item) for item in (row.get("caveats") or []) if isinstance(item, str)]
    periods = row.get("periods") if isinstance(row.get("periods"), dict) else {}
    comparison = row.get("comparison") if isinstance(row.get("comparison"), dict) else {}
    row_status = row.get("status")
    comparable = comparison.get("comparable")
    evidence_ids = [
        evidence_by_company[ticker]["evidence_id"]
        for ticker in companies
        if ticker in evidence_by_company and isinstance(evidence_by_company[ticker], dict)
    ]
    values = row.get("values") if isinstance(row.get("values"), dict) else {}
    all_computed = (
        row_status == "computed"
        and comparable is True
        and all(
            ticker in evidence_by_company
            and evidence_by_company[ticker].get("status") == "computed"
            and values.get(ticker) is not None
            for ticker in companies
        )
    )
    if all_computed:
        parts: list[str] = []
        references: list[dict[str, Any]] = []
        for ticker in companies:
            evidence = evidence_by_company[ticker]
            formatted = format_metric_value(
                evidence["value"], display, unit or _display_unit(display), evidence.get("currency")
            )
            parts.append(f"{ticker} = {formatted}")
            ref: dict[str, Any] = {
                "evidence_id": evidence["evidence_id"],
                "company": ticker,
                "metric": metric,
                "value": evidence["value"],
            }
            if evidence.get("period"):
                ref["period"] = evidence["period"]
            references.append(ref)
        period_values = [periods.get(ticker) for ticker in companies]
        period_prefix = ""
        if period_values and all(isinstance(item, str) and item for item in period_values):
            unique_periods = sorted(set(period_values))
            if len(unique_periods) == 1:
                period_prefix = f" ({unique_periods[0]})"
            else:
                period_prefix = " (" + ", ".join(f"{ticker}: {periods.get(ticker)}" for ticker in companies) + ")"
        statement = f"{label}{period_prefix}: " + "; ".join(parts) + "."
        conversions = row.get("conversions") if isinstance(row.get("conversions"), dict) else {}
        comparison_currency = row.get("comparison_currency")
        if conversions:
            caveats.append(
                "FX conversion was applied using user-supplied fx_rates; converted comparison values and "
                "differences are recorded in the structured comparison result"
                + (f" under comparison currency {comparison_currency}." if comparison_currency else ".")
            )
        else:
            differences = row.get("differences") if isinstance(row.get("differences"), dict) else {}
            diff_parts: list[str] = []
            base_default = comparison.get("base_company") or (companies[0] if companies else None)
            for ticker in companies:
                diff = differences.get(ticker)
                if not isinstance(diff, dict) or not is_finite_number(diff.get("absolute")):
                    continue
                base_company = diff.get("base_company") or base_default
                absolute_text = format_difference(
                    diff.get("absolute"), display, comparison_currency or row.get("comparison_currency")
                )
                diff_text = f"{ticker} vs {base_company}: {absolute_text}"
                if is_finite_number(diff.get("relative")):
                    diff_text += f" ({float(diff['relative']) * 100:+.2f}% relative to {base_company})"
                elif diff.get("relative_note"):
                    diff_text += f" ({diff['relative_note']})"
                diff_parts.append(diff_text)
            if diff_parts:
                statement += " Difference: " + "; ".join(diff_parts) + "."
        common_period = None
        if period_values and all(isinstance(item, str) and item for item in period_values) and len(set(period_values)) == 1:
            common_period = period_values[0]
        limitations = caveats + ["Factual comparison of reported or calculated metrics; not an investment recommendation."]
        finding_extra: dict[str, Any] = {"classification": "neutral_observation"}
        if conversions:
            finding_extra.update({
                "conversions": copy.deepcopy(conversions),
                "comparison_currency": comparison_currency,
            })
        ctx.registry.add_finding(
            type="comparison",
            status="supported",
            statement=statement,
            companies=list(companies),
            metric=metric,
            period=common_period,
            evidence_ids=[ref["evidence_id"] for ref in references],
            references=references,
            limitations=limitations,
            basis="stock_comparison",
            extra=finding_extra,
        )
        return

    status_label = row_status if isinstance(row_status, str) and row_status else "not_comparable"
    if row_status == "computed" and comparable is not True:
        status_label = "not_comparable"
    reason = row.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        reason = "; ".join(caveats) if caveats else "Comparison was not computed."
    ctx.registry.add_finding(
        type="limitation",
        status="limited",
        statement=f"{label} comparison was not computed (status: {status_label}): {reason}",
        companies=list(companies),
        metric=metric,
        period=None,
        evidence_ids=evidence_ids,
        references=[],
        limitations=caveats,
        basis="stock_comparison",
    )


def _register_correlation(ctx: ExecutionContext, item: dict[str, Any]) -> None:
    pair = [str(t) for t in (item.get("pair") or []) if isinstance(t, str)]
    status = item.get("status")
    if status not in METRIC_STATUSES:
        status = "computed" if is_finite_number(item.get("value")) else "skipped"
    value = item.get("value") if status == "computed" and is_finite_number(item.get("value")) else None
    if status == "computed" and value is None:
        status = "skipped"
    reason = item.get("reason") if status != "computed" else None
    if status != "computed" and (not isinstance(reason, str) or not reason.strip()):
        reason = "Correlation was not computed."
    sources = item.get("sources") if isinstance(item.get("sources"), list) else []
    source = summarize_sources(sources, default_type="price_history")
    evidence = ctx.registry.add_evidence(
        type="risk_metric",
        metric="correlation",
        label=ctx.metric_label("correlation"),
        company=None,
        company_name=None,
        value=value if status == "computed" else None,
        unit="number",
        display=DISPLAY_NUMBER,
        currency=None,
        period=None,
        periods_used=[],
        status=status,
        reason=reason,
        formula=item.get("formula"),
        method=item.get("method") or "direct",
        calculator=item.get("calculator"),
        basis=None,
        convention=item.get("convention"),
        inputs={
            "observations": item.get("observations"),
            "window": item.get("window"),
        },
        input_fields=[],
        assumptions=[str(a) for a in (item.get("assumptions") or []) if isinstance(a, str)],
        limitations=[],
        sources=copy.deepcopy(sources),
        source=source,
        extra={
            "category": "risk",
            "pair": pair,
            "currencies": copy.deepcopy(item.get("currencies")),
            "window": copy.deepcopy(item.get("window")),
            "observations": item.get("observations"),
        },
    )
    if not pair:
        return
    if status == "computed" and evidence.get("value") is not None:
        formatted = format_metric_value(evidence["value"], DISPLAY_NUMBER, "number")
        ctx.registry.add_finding(
            type="pairwise",
            status="supported",
            statement=(
                f"Correlation between {pair[0]} and {pair[1]} was {formatted} on common return observation dates."
            ),
            companies=pair,
            metric="correlation",
            period=None,
            evidence_ids=[evidence["evidence_id"]],
            references=[{
                "evidence_id": evidence["evidence_id"],
                "metric": "correlation",
                "value": evidence["value"],
            }],
            limitations=[
                "Linear co-movement only on common observation dates; not causation or tail dependence."
            ],
            basis="stock_comparison",
        )
    else:
        ctx.registry.add_finding(
            type="limitation",
            status="limited",
            statement=f"Correlation between {pair[0]} and {pair[1]} was not computed: {reason}",
            companies=pair,
            metric="correlation",
            period=None,
            evidence_ids=[evidence["evidence_id"]],
            references=[],
            limitations=[],
            basis="stock_comparison",
        )


def _sc_common_metadata(sc: dict[str, Any], *, scope: str) -> dict[str, Any]:
    warnings = [f"[stock_comparison] {item}" for item in (sc.get("warnings") or []) if isinstance(item, str)]
    limitations = [f"[stock_comparison] {item}" for item in (sc.get("limitations") or []) if isinstance(item, str)]
    missing_data = []
    for item in sc.get("missing_data") or []:
        if isinstance(item, dict):
            record = copy.deepcopy(item)
            record.setdefault("upstream", "stock_comparison")
            missing_data.append(record)
    assumptions = [str(item) for item in (sc.get("calculation_assumptions") or []) if isinstance(item, str)]
    sc_validation = sc.get("validation")
    upstream_entry: dict[str, Any] = {"skill": "stock-comparison", "scope": scope}
    if isinstance(sc_validation, dict):
        summary = sc_validation.get("summary") if isinstance(sc_validation.get("summary"), dict) else {}
        upstream_entry["summary"] = copy.deepcopy(summary)
        issues = sc_validation.get("issues")
        if isinstance(issues, list):
            upstream_entry["failed_checks"] = [
                copy.deepcopy(item) for item in issues
                if isinstance(item, dict) and item.get("severity") == "error"
            ]
        if isinstance(summary.get("error"), int) and summary.get("error", 0) > 0:
            warnings.append(
                f"[stock_comparison] Validation reported {summary.get('error')} error(s); inspect upstream validation details."
            )
    return {
        "warnings": warnings,
        "limitations": limitations,
        "missing_data": missing_data,
        "assumptions": assumptions,
        "data_sources": copy.deepcopy(sc.get("data_sources") or {}),
        "upstream_validation": [upstream_entry],
        "company_summaries": copy.deepcopy(sc.get("companies") or []),
        "licensing": copy.deepcopy(sc.get("licensing")) if isinstance(sc.get("licensing"), dict) else None,
    }


# ============================================================================
# Handler: compare_companies (fundamentals + valuation via Stock Comparison)
# ============================================================================

def _run_compare_companies(ctx: ExecutionContext, plan: dict[str, Any], step: dict[str, Any]) -> dict[str, Any]:
    outcome = _empty_outcome()
    step_modules: dict[str, dict[str, Any]] = {}
    for item in step.get("modules") or []:
        step_modules[item["module"]] = item
    module_states: dict[str, dict[str, Any]] = {}
    skipped_missing: list[str] = []
    for module_name, spec in step_modules.items():
        missing = list(spec.get("missing_inputs") or [])
        if missing:
            module_states[module_name] = {
                "status": "skipped",
                "reason": _module_missing_reason(missing),
                "missing_inputs": missing,
            }
            for field_name in missing:
                if field_name not in skipped_missing:
                    skipped_missing.append(field_name)
        else:
            module_states[module_name] = {"status": "completed", "reason": None, "missing_inputs": []}
    ready_modules = [name for name, state in module_states.items() if state["status"] == "completed"]
    if not ready_modules:
        outcome["status"] = "needs_input"
        outcome["reason"] = _module_missing_reason(skipped_missing) if skipped_missing else "No data available for comparison."
        outcome["modules"] = module_states
        outcome["missing_inputs"] = skipped_missing
        return outcome

    plan_companies = plan.get("companies") or []
    tickers = [company["ticker"] for company in plan_companies]
    financial_data: dict[str, Any] = {}
    for company in plan_companies:
        financial_data[company["ticker"]] = company.get("financial_report")
    if any(value is None for value in financial_data.values()):
        # Defensive: planner should have marked the module as missing.
        for module_name in ready_modules:
            module_states[module_name] = {
                "status": "skipped",
                "reason": "Financial report is missing for at least one company.",
                "missing_inputs": [
                    f"companies[{index}].financial_report"
                    for index, company in enumerate(plan_companies)
                    if company.get("financial_report") is None
                ],
            }
        outcome["status"] = "needs_input"
        outcome["reason"] = "Financial report is missing for at least one company."
        outcome["modules"] = module_states
        outcome["missing_inputs"] = sorted({f for state in module_states.values() for f in state.get("missing_inputs", [])})
        return outcome

    market = plan.get("market_data") or {}
    call_market: dict[str, Any] = {}
    if "valuation_analysis" in ready_modules and market.get("snapshots") is not None:
        call_market["snapshots"] = market["snapshots"]
    if market.get("fx_rates") is not None:
        call_market["fx_rates"] = market["fx_rates"]
    plan_licensing = plan.get("licensing") or []
    if plan_licensing:
        call_market["licensing"] = copy.deepcopy(plan_licensing)

    try:
        sc = ctx.comparison.compare(
            companies=tickers,
            financial_data=financial_data,
            market_data=call_market or None,
            mode="fundamentals",
            period=plan.get("period"),
            comparison_currency=plan.get("comparison_currency"),
            risk_free_rate=None,
            options=plan.get("options"),
            include_valuation=("valuation_analysis" in ready_modules),
        )
    except Exception as exc:
        err = error_from_exception(exc, context={"capability": "compare_companies"})
        for module_name in ready_modules:
            module_states[module_name] = {"status": "failed", "reason": err["message"], "missing_inputs": []}
        outcome["status"] = "failed"
        outcome["reason"] = err["message"]
        outcome["errors"] = [err]
        outcome["modules"] = module_states
        outcome["missing_inputs"] = skipped_missing
        return outcome

    meta = _sc_common_metadata(sc, scope="fundamentals")
    for key in ("warnings", "limitations", "missing_data", "assumptions", "upstream_validation", "company_summaries"):
        outcome[key] = meta[key]
    outcome["data_sources"] = meta["data_sources"]
    outcome["licensing"] = meta["licensing"]

    analysis_flags = plan.get("analysis") or {}
    company_names = {
        item.get("ticker"): item.get("name")
        for item in (sc.get("companies") or [])
        if isinstance(item, dict) and item.get("ticker")
    }
    for company in plan_companies:
        if not company_names.get(company["ticker"]) and company.get("name"):
            company_names[company["ticker"]] = company["name"]
    sc_data_sources = sc.get("data_sources") or {}
    financial_source_meta = sc_data_sources.get("financial_statements") if isinstance(sc_data_sources.get("financial_statements"), dict) else {}
    key_differences = ((sc.get("comparison_results") or {}).get("key_differences") or []) if isinstance(sc.get("comparison_results"), dict) else []

    # -------------------------------------------------------------- financial_analysis
    if "financial_analysis" in ready_modules:
        selected_categories = [key for key in FUNDAMENTAL_ANALYSIS_KEYS if analysis_flags.get(key) is True]
        if not selected_categories:
            module_states["financial_analysis"] = {
                "status": "skipped",
                "reason": "No fundamental analysis category was enabled.",
                "missing_inputs": [],
            }
        else:
            sc_metrics_bundles = sc.get("financial_metrics") if isinstance(sc.get("financial_metrics"), dict) else {}
            sc_comparisons = sc.get("financial_comparisons") if isinstance(sc.get("financial_comparisons"), dict) else {}
            view_companies: dict[str, Any] = {}
            comparison_views: dict[str, dict[str, Any]] = {}
            for category in selected_categories:
                comparison_views[category] = {}
                for metric in _FUNDAMENTAL_CATEGORY_METRICS[category]:
                    row = (sc_comparisons.get(category) or {}).get(metric)
                    if isinstance(row, dict):
                        comparison_views[category][metric] = row
            for company in plan_companies:
                ticker = company["ticker"]
                bundle = sc_metrics_bundles.get(ticker) if isinstance(sc_metrics_bundles.get(ticker), dict) else {}
                period = bundle.get("period")
                reporting_currency = bundle.get("reporting_currency")
                source_meta = financial_source_meta.get(ticker) if isinstance(financial_source_meta.get(ticker), dict) else {}
                metrics = bundle.get("metrics") if isinstance(bundle.get("metrics"), dict) else {}
                selected_metrics_view: dict[str, Any] = {}
                for category in selected_categories:
                    for metric in _FUNDAMENTAL_CATEGORY_METRICS[category]:
                        entry = metrics.get(metric)
                        if not isinstance(entry, dict):
                            entry = {
                                "status": "skipped",
                                "value": None,
                                "reason": "Metric entry is unavailable in the Stock Comparison result.",
                            }
                        selected_metrics_view[metric] = entry
                        _register_sc_metric_evidence(
                            ctx,
                            ticker=ticker,
                            company_name=company_names.get(ticker),
                            metric=metric,
                            entry=entry,
                            metric_type="financial_metric",
                            category=category,
                            default_display=(_FSA_DISPLAY.get(metric) or DISPLAY_NUMBER),
                            period=period,
                            fallback_currency=reporting_currency,
                            source_meta=source_meta,
                            source_default_type="financial_statement",
                        )
                view_companies[ticker] = {
                    "period": period,
                    "period_metadata": copy.deepcopy(bundle.get("period_metadata")),
                    "accounting_standard": bundle.get("accounting_standard"),
                    "reporting_currency": reporting_currency,
                    "reporting_unit": bundle.get("reporting_unit"),
                    "status": bundle.get("status"),
                    "reason": bundle.get("reason"),
                    "validation_summary": copy.deepcopy(bundle.get("validation_summary")),
                    "source": copy.deepcopy(bundle.get("source")),
                    "metrics": selected_metrics_view,
                }
            evidence_lookup: dict[str, dict[str, dict[str, Any]]] = {}
            for metric in [m for cat in selected_categories for m in _FUNDAMENTAL_CATEGORY_METRICS[cat]]:
                evidence_lookup[metric] = {}
                for ticker in tickers:
                    evidence = ctx.registry.find_evidence(company=ticker, metric=metric)
                    if evidence is not None:
                        evidence_lookup[metric][ticker] = evidence
            for category in selected_categories:
                for metric in _FUNDAMENTAL_CATEGORY_METRICS[category]:
                    row = comparison_views.get(category, {}).get(metric)
                    if row is None:
                        row = (sc_comparisons.get(category) or {}).get(metric)
                    _register_comparison_finding(
                        ctx,
                        row=row,
                        metric=metric,
                        companies=tickers,
                        evidence_by_company=evidence_lookup.get(metric, {}),
                    )
            key_diffs_fund = [
                item for item in key_differences
                if isinstance(item, dict) and item.get("category") in selected_categories
            ]
            module_result = {
                "module": "stock_comparison_fundamentals",
                "status": "computed",
                "categories": selected_categories,
                "reporting_periods": copy.deepcopy(sc.get("reporting_periods")),
                "companies": view_companies,
                "comparisons": comparison_views,
                "key_differences": copy.deepcopy(key_diffs_fund),
            }
            outcome["results"]["financial_analysis"] = module_result
            module_states["financial_analysis"] = {"status": "completed", "reason": None, "missing_inputs": []}

    # -------------------------------------------------------------- valuation_analysis
    if "valuation_analysis" in ready_modules:
        sc_valuation_bundles = sc.get("valuation_metrics") if isinstance(sc.get("valuation_metrics"), dict) else {}
        sc_valuation_comparisons = sc.get("valuation_comparisons") if isinstance(sc.get("valuation_comparisons"), dict) else {}
        view_valuation: dict[str, Any] = {}
        comparison_views_val: dict[str, Any] = {}
        for metric in _VALUATION_ORDER:
            row = sc_valuation_comparisons.get(metric)
            if isinstance(row, dict):
                comparison_views_val[metric] = row
        for company in plan_companies:
            ticker = company["ticker"]
            bundle = sc_valuation_bundles.get(ticker) if isinstance(sc_valuation_bundles.get(ticker), dict) else {}
            source_meta = financial_source_meta.get(ticker) if isinstance(financial_source_meta.get(ticker), dict) else {}
            reporting_currency = None
            fm_bundle = (sc.get("financial_metrics") or {}).get(ticker) if isinstance(sc.get("financial_metrics"), dict) else None
            if isinstance(fm_bundle, dict):
                reporting_currency = fm_bundle.get("reporting_currency")
            # Invalid snapshots return a bundle with period=None; retain the
            # aligned reporting period carried by the fundamentals bundle so
            # valuation evidence satisfies the provenance period contract.
            period = bundle.get("period") or (
                fm_bundle.get("period") if isinstance(fm_bundle, dict) else None
            ) or plan.get("period")
            metrics = bundle.get("metrics") if isinstance(bundle.get("metrics"), dict) else {}
            selected_metrics_view = {}
            for metric in _VALUATION_ORDER:
                entry = metrics.get(metric)
                if not isinstance(entry, dict):
                    entry = {
                        "status": "skipped",
                        "value": None,
                        "reason": "Valuation metric entry is unavailable in the Stock Comparison result.",
                    }
                selected_metrics_view[metric] = entry
                _register_sc_metric_evidence(
                    ctx,
                    ticker=ticker,
                    company_name=company_names.get(ticker),
                    metric=metric,
                    entry=entry,
                    metric_type="valuation_metric",
                    category="valuation",
                    default_display=DISPLAY_NUMBER,
                    period=period,
                    fallback_currency=reporting_currency or bundle.get("currency"),
                    source_meta=source_meta,
                    source_default_type="valuation_inputs",
                    extra={"observation_date": bundle.get("observation_date")},
                )
            view_valuation[ticker] = {
                "observation_date": bundle.get("observation_date"),
                "price": bundle.get("price"),
                "currency": bundle.get("currency"),
                "shares_outstanding": bundle.get("shares_outstanding"),
                "share_class": bundle.get("share_class"),
                "source": bundle.get("source"),
                "data_timestamp": bundle.get("data_timestamp"),
                "period": period,
                "status": bundle.get("status"),
                "metrics": selected_metrics_view,
                "conversions": copy.deepcopy(bundle.get("conversions")),
                "issues": copy.deepcopy(bundle.get("issues")),
            }
        evidence_lookup_val: dict[str, dict[str, dict[str, Any]]] = {}
        for metric in _VALUATION_ORDER:
            evidence_lookup_val[metric] = {}
            for ticker in tickers:
                evidence = ctx.registry.find_evidence(company=ticker, metric=metric)
                if evidence is not None:
                    evidence_lookup_val[metric][ticker] = evidence
        for metric in _VALUATION_ORDER:
            _register_comparison_finding(
                ctx,
                row=comparison_views_val.get(metric) or sc_valuation_comparisons.get(metric),
                metric=metric,
                companies=tickers,
                evidence_by_company=evidence_lookup_val.get(metric, {}),
            )
        key_diffs_val = [
            item for item in key_differences
            if isinstance(item, dict) and item.get("category") == "valuation"
        ]
        module_result_val = {
            "module": "stock_comparison_valuation",
            "status": "computed",
            "reporting_periods": copy.deepcopy(sc.get("reporting_periods")),
            "companies": view_valuation,
            "comparisons": comparison_views_val,
            "key_differences": copy.deepcopy(key_diffs_val),
        }
        outcome["results"]["valuation_analysis"] = module_result_val
        module_states["valuation_analysis"] = {"status": "completed", "reason": None, "missing_inputs": []}

    outcome["status"] = "completed"
    outcome["modules"] = module_states
    outcome["missing_inputs"] = skipped_missing
    return outcome


# ============================================================================
# Handler: analyze_historical_performance (historical + risk via Stock Comparison)
# ============================================================================

def _run_historical_performance(ctx: ExecutionContext, plan: dict[str, Any], step: dict[str, Any]) -> dict[str, Any]:
    outcome = _empty_outcome()
    step_modules: dict[str, dict[str, Any]] = {}
    for item in step.get("modules") or []:
        step_modules[item["module"]] = item
    module_states: dict[str, dict[str, Any]] = {}
    skipped_missing: list[str] = []
    for module_name, spec in step_modules.items():
        missing = list(spec.get("missing_inputs") or [])
        if missing:
            module_states[module_name] = {
                "status": "skipped",
                "reason": _module_missing_reason(missing),
                "missing_inputs": missing,
            }
            for field_name in missing:
                if field_name not in skipped_missing:
                    skipped_missing.append(field_name)
        else:
            module_states[module_name] = {"status": "completed", "reason": None, "missing_inputs": []}
    ready_modules = [name for name, state in module_states.items() if state["status"] == "completed"]
    if not ready_modules:
        outcome["status"] = "needs_input"
        outcome["reason"] = _module_missing_reason(skipped_missing) if skipped_missing else "No data available for historical analysis."
        outcome["modules"] = module_states
        outcome["missing_inputs"] = skipped_missing
        return outcome

    plan_companies = plan.get("companies") or []
    tickers = [company["ticker"] for company in plan_companies]
    market = plan.get("market_data") or {}
    if not isinstance(market.get("prices"), dict) or not market.get("prices"):
        for module_name in ready_modules:
            module_states[module_name] = {
                "status": "skipped",
                "reason": "Historical price series is missing.",
                "missing_inputs": ["market_data.prices"],
            }
        outcome["status"] = "needs_input"
        outcome["reason"] = "Historical price series is missing."
        outcome["modules"] = module_states
        outcome["missing_inputs"] = ["market_data.prices"]
        return outcome

    call_market: dict[str, Any] = {"prices": market["prices"]}
    if market.get("benchmarks") is not None:
        call_market["benchmarks"] = market["benchmarks"]
    if market.get("snapshots") is not None:
        call_market["snapshots"] = market["snapshots"]
    if market.get("fx_rates") is not None:
        call_market["fx_rates"] = market["fx_rates"]
    plan_licensing = plan.get("licensing") or []
    if plan_licensing:
        call_market["licensing"] = copy.deepcopy(plan_licensing)

    try:
        sc = ctx.comparison.compare(
            companies=tickers,
            financial_data=None,
            market_data=call_market,
            mode="historical_performance",
            period=None,
            comparison_currency=None,
            risk_free_rate=plan.get("risk_free_rate"),
            options=plan.get("options"),
        )
    except Exception as exc:
        err = error_from_exception(exc, context={"capability": "analyze_historical_performance"})
        for module_name in ready_modules:
            module_states[module_name] = {"status": "failed", "reason": err["message"], "missing_inputs": []}
        outcome["status"] = "failed"
        outcome["reason"] = err["message"]
        outcome["errors"] = [err]
        outcome["modules"] = module_states
        outcome["missing_inputs"] = skipped_missing
        return outcome

    meta = _sc_common_metadata(sc, scope="historical_performance")
    for key in ("warnings", "limitations", "missing_data", "assumptions", "upstream_validation", "company_summaries"):
        outcome[key] = meta[key]
    outcome["data_sources"] = meta["data_sources"]
    outcome["licensing"] = meta["licensing"]

    company_names = {
        item.get("ticker"): item.get("name")
        for item in (sc.get("companies") or [])
        if isinstance(item, dict) and item.get("ticker")
    }
    for company in plan_companies:
        if not company_names.get(company["ticker"]) and company.get("name"):
            company_names[company["ticker"]] = company["name"]
    sc_data_sources = sc.get("data_sources") or {}
    price_source_meta = sc_data_sources.get("price_history") if isinstance(sc_data_sources.get("price_history"), dict) else {}
    key_differences = ((sc.get("comparison_results") or {}).get("key_differences") or []) if isinstance(sc.get("comparison_results"), dict) else []

    if "historical_performance" in ready_modules:
        sc_hist_bundles = sc.get("historical_performance_metrics") if isinstance(sc.get("historical_performance_metrics"), dict) else {}
        sc_hist = sc.get("historical_comparisons") if isinstance(sc.get("historical_comparisons"), dict) else {}
        hist_rows = sc_hist.get("metrics") if isinstance(sc_hist.get("metrics"), dict) else {}
        view_hist: dict[str, Any] = {}
        evidence_lookup_hist: dict[str, dict[str, dict[str, Any]]] = {metric: {} for metric in _HISTORICAL_ORDER}
        for company in plan_companies:
            ticker = company["ticker"]
            bundle = sc_hist_bundles.get(ticker) if isinstance(sc_hist_bundles.get(ticker), dict) else {}
            metrics = bundle.get("metrics") if isinstance(bundle.get("metrics"), dict) else {}
            selected_metrics_view: dict[str, Any] = {}
            source_meta = price_source_meta.get(ticker) if isinstance(price_source_meta.get(ticker), dict) else {}
            for metric in _HISTORICAL_ORDER:
                entry = metrics.get(metric)
                if not isinstance(entry, dict):
                    entry = {
                        "status": "skipped",
                        "value": None,
                        "reason": bundle.get("reason") or "Historical metric entry is unavailable.",
                    }
                selected_metrics_view[metric] = entry
                record = _register_sc_metric_evidence(
                    ctx,
                    ticker=ticker,
                    company_name=company_names.get(ticker),
                    metric=metric,
                    entry=entry,
                    metric_type="historical_performance_metric",
                    category="historical",
                    default_display=DISPLAY_PERCENT,
                    period=None,
                    fallback_currency=None,
                    source_meta=source_meta,
                    source_default_type="price_history",
                    extra={"price_basis": bundle.get("price_basis"), "window": copy.deepcopy(bundle.get("window"))},
                )
                evidence_lookup_hist[metric][ticker] = record
            view_hist[ticker] = {
                "ticker": bundle.get("ticker", ticker),
                "status": bundle.get("status"),
                "reason": bundle.get("reason"),
                "price_basis": bundle.get("price_basis"),
                "currency": bundle.get("currency"),
                "window": copy.deepcopy(bundle.get("window")),
                "metrics": selected_metrics_view,
            }
        for metric in _HISTORICAL_ORDER:
            _register_comparison_finding(
                ctx,
                row=hist_rows.get(metric),
                metric=metric,
                companies=tickers,
                evidence_by_company=evidence_lookup_hist[metric],
            )
        key_diffs_hist = [
            item for item in key_differences
            if isinstance(item, dict) and item.get("metric") in _HISTORICAL_ORDER
        ]
        outcome["results"]["historical_performance"] = {
            "module": "stock_comparison_historical",
            "status": "computed",
            "price_basis": "adjusted_close" if (sc.get("options") or {}).get("use_adjusted_close") else "close",
            "options": copy.deepcopy(sc.get("options")),
            "companies": view_hist,
            "comparisons": copy.deepcopy(hist_rows),
            "relative_performance": copy.deepcopy(sc_hist.get("relative_performance") or []),
            "key_differences": copy.deepcopy(key_diffs_hist),
        }
        module_states["historical_performance"] = {"status": "completed", "reason": None, "missing_inputs": []}

    if "risk_analysis" in ready_modules:
        sc_risk_metrics = sc.get("risk_metrics") if isinstance(sc.get("risk_metrics"), dict) else {}
        sc_risk = sc.get("risk_comparisons") if isinstance(sc.get("risk_comparisons"), dict) else {}
        risk_rows = sc_risk.get("metrics") if isinstance(sc_risk.get("metrics"), dict) else {}
        correlations = sc_risk.get("correlations") if isinstance(sc_risk.get("correlations"), list) else []
        view_risk: dict[str, Any] = {}
        evidence_lookup_risk: dict[str, dict[str, dict[str, Any]]] = {metric: {} for metric in _RISK_ORDER}
        for company in plan_companies:
            ticker = company["ticker"]
            bundle = sc_risk_metrics.get(ticker) if isinstance(sc_risk_metrics.get(ticker), dict) else {}
            source_meta = price_source_meta.get(ticker) if isinstance(price_source_meta.get(ticker), dict) else {}
            selected_metrics_view = {}
            for metric in _RISK_ORDER:
                entry = bundle.get(metric)
                if not isinstance(entry, dict):
                    entry = {
                        "status": "skipped",
                        "value": None,
                        "reason": "Risk metric entry is unavailable in the Stock Comparison result.",
                    }
                selected_metrics_view[metric] = entry
                record = _register_sc_metric_evidence(
                    ctx,
                    ticker=ticker,
                    company_name=company_names.get(ticker),
                    metric=metric,
                    entry=entry,
                    metric_type="risk_metric",
                    category="risk",
                    default_display=DISPLAY_NUMBER,
                    period=None,
                    fallback_currency=None,
                    source_meta=source_meta,
                    source_default_type="risk_inputs",
                    extra={"window": copy.deepcopy(entry.get("window"))},
                )
                evidence_lookup_risk[metric][ticker] = record
            view_risk[ticker] = selected_metrics_view
        for metric in _RISK_ORDER:
            _register_comparison_finding(
                ctx,
                row=risk_rows.get(metric),
                metric=metric,
                companies=tickers,
                evidence_by_company=evidence_lookup_risk[metric],
            )
        for item in correlations:
            if isinstance(item, dict):
                _register_correlation(ctx, item)
        key_diffs_risk = [
            item for item in key_differences
            if isinstance(item, dict) and item.get("metric") not in _HISTORICAL_ORDER
            and item.get("metric") not in ("market_cap", "pe_ratio", "forward_pe", "earnings_yield", "pb_ratio", "ps_ratio", "enterprise_value", "ev_ebitda", "eps")
            and item.get("metric") not in _FUNDAMENTAL_CATEGORY_METRICS["profitability"] + _FUNDAMENTAL_CATEGORY_METRICS["liquidity"] + _FUNDAMENTAL_CATEGORY_METRICS["leverage"] + _FUNDAMENTAL_CATEGORY_METRICS["cash_flow"] + _FUNDAMENTAL_CATEGORY_METRICS["efficiency"]
        ]
        outcome["results"]["risk_analysis"] = {
            "module": "stock_comparison_risk",
            "status": "computed",
            "companies": view_risk,
            "comparisons": copy.deepcopy(risk_rows),
            "correlations": copy.deepcopy(correlations),
            "key_differences": copy.deepcopy(key_diffs_risk),
        }
        module_states["risk_analysis"] = {"status": "completed", "reason": None, "missing_inputs": []}

    outcome["status"] = "completed"
    outcome["modules"] = module_states
    outcome["missing_inputs"] = skipped_missing
    return outcome


# ============================================================================
# Relative strengths and risk observations (deterministic, factual)
# ============================================================================

def _add_relative_observations(ctx: ExecutionContext) -> None:
    key_differences: list[dict[str, Any]] = []
    for module_name in ("financial_analysis", "valuation_analysis", "historical_performance", "risk_analysis"):
        view = ctx.results.get(module_name)
        if not isinstance(view, dict):
            continue
        for item in view.get("key_differences") or []:
            if isinstance(item, dict) and item not in key_differences:
                key_differences.append(item)
    if not key_differences:
        return

    strengths_added = 0
    risks_added = 0
    for item in key_differences:
        if strengths_added >= _MAX_STRENGTH_FINDINGS and risks_added >= _MAX_RISK_FINDINGS:
            break
        metric = item.get("metric")
        if not isinstance(metric, str):
            continue
        display = item.get("display")
        unit = item.get("unit")
        if display == DISPLAY_CURRENCY or unit == "currency":
            continue
        label = item.get("label") or ctx.metric_label(metric)
        base = item.get("base_company")
        companies_list = item.get("companies") if isinstance(item.get("companies"), list) else []
        if not base and companies_list:
            base = companies_list[0]
        if not isinstance(base, str):
            continue
        values = item.get("values") if isinstance(item.get("values"), dict) else {}
        differences = item.get("differences") if isinstance(item.get("differences"), dict) else {}
        caveats = [str(c) for c in (item.get("caveats") or []) if isinstance(c, str)]
        standard_note = (
            "Relative observation of reported or calculated metrics; may reflect business model, leverage, "
            "accounting measurement, scale or period effects and is not an investment recommendation."
        )
        for other, diff in differences.items():
            if not isinstance(other, str) or other == base or not isinstance(diff, dict):
                continue
            value_base = values.get(base)
            value_other = values.get(other)
            if not (is_finite_number(value_base) and is_finite_number(value_other)):
                continue
            if abs(float(value_other) - float(value_base)) <= 1e-12:
                continue
            ev_base = ctx.registry.find_evidence(company=base, metric=metric, status="computed")
            ev_other = ctx.registry.find_evidence(company=other, metric=metric, status="computed")
            if ev_base is None or ev_other is None:
                continue
            diff_base = value_base
            diff_other = value_other

            def make_reference(evidence: dict[str, Any], ticker: str) -> dict[str, Any]:
                ref: dict[str, Any] = {
                    "evidence_id": evidence["evidence_id"],
                    "company": ticker,
                    "metric": metric,
                    "value": evidence["value"],
                }
                if evidence.get("period"):
                    ref["period"] = evidence["period"]
                return ref

            # Relative strength
            if strengths_added < _MAX_STRENGTH_FINDINGS:
                stronger: str | None = None
                weaker: str | None = None
                if metric in _HIGHER_IS_STRENGTH:
                    if diff_other > diff_base:
                        stronger, weaker = other, base
                    else:
                        stronger, weaker = base, other
                elif metric in _LOWER_IS_STRENGTH:
                    if diff_other < diff_base:
                        stronger, weaker = other, base
                    else:
                        stronger, weaker = base, other
                if stronger and weaker:
                    ev_strong = ev_other if stronger == other else ev_base
                    ev_weak = ev_base if weaker == base else ev_other
                    strong_value = float(values.get(stronger))
                    weak_value = float(values.get(weaker))
                    if (
                        ev_strong.get("status") == "computed"
                        and ev_weak.get("status") == "computed"
                        and _relative_advantage_is_supported(metric, strong_value, weak_value)
                    ):
                        period = ev_strong.get("period")
                        period_text = f" ({period})" if isinstance(period, str) and period and ev_weak.get("period") == period else ""
                        fmt_strong = format_metric_value(ev_strong["value"], display, unit or _display_unit(display), ev_strong.get("currency"))
                        fmt_weak = format_metric_value(ev_weak["value"], display, unit or _display_unit(display), ev_weak.get("currency"))
                        before = len(ctx.registry.list_findings())
                        ctx.registry.add_finding(
                            type="relative_strength",
                            status="supported",
                            statement=(
                                f"Relative financial advantage (not an absolute strength rating) - {label}{period_text}: "
                                f"{stronger} {fmt_strong} vs {weaker} {fmt_weak} "
                                "(factual relative observation; not an investment recommendation)."
                            ),
                            companies=[stronger, weaker],
                            metric=metric,
                            period=period if isinstance(period, str) and period else None,
                            evidence_ids=[ev_strong["evidence_id"], ev_weak["evidence_id"]],
                            references=[make_reference(ev_strong, stronger), make_reference(ev_weak, weaker)],
                            limitations=caveats + [standard_note],
                            basis="relative_financial_advantage",
                            extra={"classification": "relative_financial_advantage"},
                        )
                        if len(ctx.registry.list_findings()) > before:
                            strengths_added += 1

            # Relative risk observation
            if risks_added < _MAX_RISK_FINDINGS:
                riskier: str | None = None
                safer: str | None = None
                if metric in _HIGHER_IS_RISK:
                    if diff_other > diff_base:
                        riskier, safer = other, base
                    else:
                        riskier, safer = base, other
                elif metric in _LOWER_IS_RISK:
                    if diff_other < diff_base:
                        riskier, safer = other, base
                    else:
                        riskier, safer = base, other
                if riskier and safer:
                    ev_risk = ev_other if riskier == other else ev_base
                    ev_safe = ev_base if safer == base else ev_other
                    if (
                        ev_risk.get("status") == "computed"
                        and ev_safe.get("status") == "computed"
                        and _financial_risk_observation_is_supported(
                            metric, float(values.get(riskier)), float(values.get(safer))
                        )
                    ):
                        period = ev_risk.get("period")
                        period_text = f" ({period})" if isinstance(period, str) and period and ev_safe.get("period") == period else ""
                        fmt_risk = format_metric_value(ev_risk["value"], display, unit or _display_unit(display), ev_risk.get("currency"))
                        fmt_safe = format_metric_value(ev_safe["value"], display, unit or _display_unit(display), ev_safe.get("currency"))
                        before = len(ctx.registry.list_findings())
                        ctx.registry.add_finding(
                            type="risk_observation",
                            status="supported",
                            statement=(
                                f"Relative financial-risk observation (not an absolute risk rating or risk assessment) - {label}{period_text}: "
                                f"{riskier} {fmt_risk} vs {safer} {fmt_safe} "
                                "(factual relative observation; not an investment recommendation)."
                            ),
                            companies=[riskier, safer],
                            metric=metric,
                            period=period if isinstance(period, str) and period else None,
                            evidence_ids=[ev_risk["evidence_id"], ev_safe["evidence_id"]],
                            references=[make_reference(ev_risk, riskier), make_reference(ev_safe, safer)],
                            limitations=caveats + [standard_note],
                            basis="financial_risk_observation",
                            extra={"classification": "financial_risk_observation"},
                        )
                        if len(ctx.registry.list_findings()) > before:
                            risks_added += 1


# ============================================================================
# Explicit handler registration and executor
# ============================================================================

register_handler("calculate_financial_metric", _run_financial_calculation)
register_handler("analyze_financial_statements", _fsa_company_analysis_outcome)
register_handler("compare_companies", _run_compare_companies)
register_handler("analyze_historical_performance", _run_historical_performance)


class ResearchExecutor:
    """Deterministic execution engine for compiled research plans."""

    def __init__(
        self,
        *,
        calculator_adapter: CalculatorAdapter | None = None,
        statement_adapter: StatementAdapter | None = None,
        comparison_adapter: ComparisonAdapter | None = None,
    ) -> None:
        self.calculator = calculator_adapter or CalculatorAdapter()
        self.statements = statement_adapter or StatementAdapter()
        self.comparison = comparison_adapter or ComparisonAdapter()

    def execute(self, compiled: dict[str, Any]) -> dict[str, Any]:
        request_id = compiled.get("request_id")
        task_type = compiled.get("task_type")
        plan = compiled.get("plan")

        if not compiled.get("valid") or not isinstance(plan, dict):
            return self._assemble_invalid(compiled, request_id, task_type)

        steps = compiled.get("steps") or []
        ctx = ExecutionContext(
            plan=plan,
            compiled=compiled,
            calculator=self.calculator,
            statements=self.statements,
            comparison=self.comparison,
        )
        _dedupe_extend(ctx.warnings, compiled.get("warnings"))
        _dedupe_extend(ctx.missing_inputs, compiled.get("missing_inputs"))
        for item in compiled.get("input_issues") or []:
            if isinstance(item, dict) and item not in ctx.input_issues:
                ctx.input_issues.append(copy.deepcopy(item))

        if not steps:
            if ctx.missing_inputs:
                return self._assemble(ctx, request_id, task_type, status="needs_input", step_records=[])
            ctx.errors.append(_error(
                "no_capability_steps",
                "The research plan produced no executable capability steps.",
            ))
            return self._assemble(ctx, request_id, task_type, status="failed", step_records=[])

        step_records: list[dict[str, Any]] = []
        step_status_by_id: dict[str, str] = {}
        for step in steps:
            step_id = str(step.get("step_id"))
            capability = step.get("capability")
            capability_meta = get_capability(capability) if capability in (
                "calculate_financial_metric", "analyze_financial_statements",
                "compare_companies", "analyze_historical_performance",
            ) else {}
            failed_dependencies = [
                dep for dep in (step.get("depends_on") or [])
                if step_status_by_id.get(str(dep)) != "completed"
            ]
            if failed_dependencies:
                modules_out = {
                    item["module"]: {
                        "status": "skipped",
                        "reason": f"Dependency step(s) did not complete: {', '.join(failed_dependencies)}.",
                        "missing_inputs": [],
                    }
                    for item in (step.get("modules") or [])
                    if isinstance(item, dict) and item.get("module")
                }
                outcome = _empty_outcome("needs_input")
                outcome["reason"] = f"Dependency step(s) did not complete: {', '.join(failed_dependencies)}."
                outcome["modules"] = modules_out
            else:
                handler = get_handler(capability) if isinstance(capability, str) else None
                if handler is None:
                    err = _error(
                        "capability_unavailable",
                        f"Capability '{capability}' has no registered handler.",
                        details={"capability": capability},
                    )
                    outcome = _empty_outcome("failed")
                    outcome["errors"] = [err]
                    outcome["reason"] = err["message"]
                    outcome["modules"] = {
                        item["module"]: {"status": "failed", "reason": err["message"], "missing_inputs": []}
                        for item in (step.get("modules") or [])
                        if isinstance(item, dict) and item.get("module")
                    }
                else:
                    try:
                        outcome = handler(ctx, plan, step)
                    except Exception as exc:  # pragma: no cover - defensive boundary
                        err = error_from_exception(exc, context={"capability": capability})
                        outcome = _empty_outcome("failed")
                        outcome["errors"] = [err]
                        outcome["reason"] = err["message"]
                        outcome["modules"] = {
                            item["module"]: {"status": "failed", "reason": err["message"], "missing_inputs": []}
                            for item in (step.get("modules") or [])
                            if isinstance(item, dict) and item.get("module")
                        }
            record = ctx.merge_outcome(outcome)
            record.update({
                "step_id": step_id,
                "capability": capability,
                "skill": capability_meta.get("skill"),
                "depends_on": list(step.get("depends_on") or []),
            })
            step_records.append(record)
            step_status_by_id[step_id] = record.get("status", "failed")

        _add_relative_observations(ctx)

        completed_modules = [m for m in MODULES if ctx.module_statuses.get(m, {}).get("status") == "completed"]
        skipped_modules = [m for m in MODULES if ctx.module_statuses.get(m, {}).get("status") == "skipped"]
        failed_modules = [m for m in MODULES if ctx.module_statuses.get(m, {}).get("status") == "failed"]

        if ctx.errors or failed_modules:
            if completed_modules:
                status = "partial"
            elif failed_modules:
                status = "failed"
            elif ctx.missing_inputs or skipped_modules:
                status = "needs_input"
            else:
                status = "failed"
        else:
            if completed_modules and not skipped_modules:
                status = "completed"
            elif completed_modules:
                status = "partial"
            elif skipped_modules or ctx.missing_inputs:
                status = "needs_input"
            else:
                status = "failed"
                if not ctx.errors:
                    ctx.errors.append(_error(
                        "no_modules_completed",
                        "No analysis module completed successfully.",
                    ))

        return self._assemble(ctx, request_id, task_type, status=status, step_records=step_records)

    # ------------------------------------------------------------------ assembly
    def _assemble_invalid(
        self,
        compiled: dict[str, Any],
        request_id: str | None,
        task_type: str | None,
    ) -> dict[str, Any]:
        errors = copy.deepcopy(compiled.get("errors") or [])
        warnings = [str(w) for w in (compiled.get("warnings") or [])]
        missing_inputs = [str(m) for m in (compiled.get("missing_inputs") or [])]
        input_issues = copy.deepcopy(compiled.get("input_issues") or [])
        result: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "skill": {"name": SKILL_NAME, "version": SKILL_VERSION},
            "request_id": request_id,
            "status": "failed",
            "task_type": task_type,
            "companies": [],
            "execution": {
                "plan_valid": False,
                "steps": [],
                "modules": {},
                "completed_modules": [],
                "skipped_modules": [],
                "failed_modules": [],
            },
            "completed_modules": [],
            "skipped_modules": [],
            "failed_modules": [],
            "missing_inputs": missing_inputs,
            "results": {slot: None for slot in RESULT_SLOTS},
            "evidence": [],
            "findings": [],
            "warnings": warnings,
            "errors": errors,
            "limitations": list(_BASE_LIMITATIONS),
            "missing_data": [],
            "data_sources": {},
            "sources": [],
            "calculation_assumptions": list(_BASE_ASSUMPTIONS),
            "licensing": {"notice": DATA_USAGE_NOTICE, "metadata": []},
            "validation": {
                "plan_valid": False,
                "plan_errors": copy.deepcopy(errors),
                "plan_warnings": list(warnings),
                "input_issues": input_issues,
                "upstream": [],
            },
        }
        assert_json_safe(result)
        return result

    def _assemble(
        self,
        ctx: ExecutionContext,
        request_id: str | None,
        task_type: str | None,
        *,
        status: str,
        step_records: list[dict[str, Any]],
    ) -> dict[str, Any]:
        if status not in EXECUTION_STATUSES:  # pragma: no cover - defensive
            status = "failed"
        plan = ctx.plan or {}
        plan_companies = plan.get("companies") or []
        companies_out: list[dict[str, Any]] = []
        for company in plan_companies:
            ticker = company.get("ticker")
            summary = ctx.company_summaries.get(ticker)
            if isinstance(summary, dict):
                companies_out.append(copy.deepcopy(summary))
            else:
                companies_out.append({
                    "ticker": ticker,
                    "original_ticker": company.get("original_ticker") or ticker,
                    "name": company.get("name"),
                    "market": company.get("market"),
                    "listing_market": None,
                    "share_class": None,
                    "accounting_standard": "unknown",
                    "reporting_currency": None,
                    "fiscal_year_end": None,
                    "periods": [],
                    "data_available": {
                        "financial_statements": bool(company.get("financial_report") is not None),
                        "market_snapshot": False,
                        "price_history": False,
                        "benchmark": False,
                        "price_source": None,
                    },
                })
        # Include any company summaries supplied by upstream Skills that are not in the plan order.
        for ticker, summary in ctx.company_summaries.items():
            if ticker not in {c.get("ticker") for c in companies_out} and isinstance(summary, dict):
                companies_out.append(copy.deepcopy(summary))

        completed_modules = [m for m in MODULES if ctx.module_statuses.get(m, {}).get("status") == "completed"]
        skipped_modules = [m for m in MODULES if ctx.module_statuses.get(m, {}).get("status") == "skipped"]
        failed_modules = [m for m in MODULES if ctx.module_statuses.get(m, {}).get("status") == "failed"]

        limitations: list[str] = list(_BASE_LIMITATIONS)
        _dedupe_extend(limitations, ctx.limitations)
        assumptions: list[str] = list(_BASE_ASSUMPTIONS)
        _dedupe_extend(assumptions, ctx.assumptions)
        warnings: list[str] = []
        _dedupe_extend(warnings, ctx.warnings)
        missing_inputs: list[str] = []
        _dedupe_extend(missing_inputs, ctx.missing_inputs)
        errors = copy.deepcopy(ctx.errors)
        evidence = ctx.registry.list_evidence()
        findings = ctx.registry.list_findings()
        sources = ctx.registry.source_summary()

        if not ctx.licensing.get("metadata") and plan.get("licensing"):
            fallback_metadata = _normalize_licensing_records(plan.get("licensing"))
            if fallback_metadata:
                ctx.licensing["metadata"] = fallback_metadata
        licensing = {
            "notice": ctx.licensing.get("notice") or DATA_USAGE_NOTICE,
            "metadata": copy.deepcopy(ctx.licensing.get("metadata") or []),
        }

        execution = {
            "plan_valid": True,
            "steps": copy.deepcopy(step_records),
            "modules": copy.deepcopy(ctx.module_statuses),
            "completed_modules": completed_modules,
            "skipped_modules": skipped_modules,
            "failed_modules": failed_modules,
        }
        validation = {
            "plan_valid": True,
            "plan_errors": [],
            "plan_warnings": list(ctx.compiled.get("warnings") or []),
            "input_issues": copy.deepcopy(ctx.input_issues),
            "upstream": copy.deepcopy(ctx.upstream_validation),
        }
        result: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "skill": {"name": SKILL_NAME, "version": SKILL_VERSION},
            "request_id": request_id,
            "status": status,
            "task_type": task_type,
            "companies": companies_out,
            "execution": execution,
            "completed_modules": completed_modules,
            "skipped_modules": skipped_modules,
            "failed_modules": failed_modules,
            "missing_inputs": missing_inputs,
            "results": copy.deepcopy(ctx.results),
            "evidence": evidence,
            "findings": findings,
            "warnings": warnings,
            "errors": errors,
            "limitations": limitations,
            "missing_data": copy.deepcopy(ctx.missing_data),
            "data_sources": copy.deepcopy(ctx.data_sources),
            "sources": sources,
            "calculation_assumptions": assumptions,
            "licensing": licensing,
            "validation": validation,
        }
        assert_json_safe(result)
        return result
