"""Shared constants, statuses, structured errors and helpers for the
Financial Research Assistant.

This module contains no financial formulas and no LLM or network logic.
It defines the neutral vocabulary used by the planner, executor, validator,
evidence registry, report builder and adapters.
"""
from __future__ import annotations

import math
from typing import Any

SCHEMA_VERSION = "1.0"
SKILL_NAME = "financial-research-assistant"
SKILL_VERSION = "1.0.0"

TASK_TYPES = (
    "financial_calculation",
    "company_analysis",
    "company_comparison",
    "historical_performance",
    "comprehensive_research",
)

ANALYSIS_MODULES = (
    "profitability",
    "liquidity",
    "leverage",
    "cash_flow",
    "efficiency",
    "valuation",
    "historical_performance",
    "risk",
)

FUNDAMENTAL_ANALYSIS_KEYS = (
    "profitability",
    "liquidity",
    "leverage",
    "cash_flow",
    "efficiency",
)

MARKET_ANALYSIS_KEYS = (
    "valuation",
    "historical_performance",
    "risk",
)

MODULES = (
    "financial_calculation",
    "financial_analysis",
    "valuation_analysis",
    "historical_performance",
    "risk_analysis",
)

RESULT_SLOTS = (
    "financial_calculation",
    "financial_analysis",
    "valuation_analysis",
    "historical_performance",
    "risk_analysis",
)

EXECUTION_STATUSES = ("completed", "partial", "failed", "needs_input")
STEP_STATUSES = ("completed", "skipped", "needs_input", "failed")

METRIC_STATUSES = ("computed", "skipped", "incomplete", "not_comparable", "invalid_input")

FINDING_TYPES = (
    "metric",
    "comparison",
    "calculation",
    "pairwise",
    "relative_strength",
    "risk_observation",
    "limitation",
    "hypothesis",
)
FINDING_STATUSES = ("supported", "limited", "hypothesis")
QUANTITATIVE_FINDING_TYPES = (
    "metric",
    "comparison",
    "calculation",
    "pairwise",
    "relative_strength",
    "risk_observation",
)

DISPLAY_PERCENT = "percent"
DISPLAY_MULTIPLE = "multiple"
DISPLAY_NUMBER = "number"
DISPLAY_CURRENCY = "currency"

REPORT_FORMATS = ("json", "markdown")
OUTPUT_LANGUAGES = ("en",)

EVIDENCE_ID_PREFIX = "EV"
FINDING_ID_PREFIX = "F"

DEFAULT_REQUEST_ID = "research-001"

FINANCIAL_REPORT_EXTENSIONS = (".pdf", ".xlsx", ".csv", ".json")
MARKET_DATA_EXTENSIONS = (".csv", ".xlsx", ".json")
SUPPORTED_COMPARISON_CURRENCIES = ("USD", "HKD", "CNY")

LICENSING_FIELDS = (
    "source_name",
    "source_url",
    "license_name",
    "usage_scope",
    "redistribution_allowed",
    "commercial_use_allowed",
    "license_verified",
)
LICENSING_OPTIONAL_KEYS = ("scope", "ticker")

DATA_USAGE_NOTICE = (
    "All financial and market data must be supplied locally by the user. The assistant does "
    "not retrieve market data, upload files or assume that supplied data is copyright-free or "
    "redistributable. Unknown licensing status remains unknown; users are responsible for "
    "ensuring they have the rights to process, store and share their supplied datasets, and "
    "source datasets are not redistributed with generated reports."
)

# Structured data-source availability vocabulary. A record is reported as
# supplied only when its explicit status (or legacy file metadata type) confirms
# that usable data was provided. Unavailable, invalid and not-requested records
# must never be advertised as supplied.
DATA_SOURCE_AVAILABLE_STATUSES = ("ok", "provided", "available")
DATA_SOURCE_INACTIVE_STATUSES = ("not_requested", "unavailable", "invalid_input")
DATA_SOURCE_LEGACY_TYPES = ("file", "fsa_result", "normalized_payload")


def data_source_status(record: Any) -> str | None:
    """Return the normalized availability status for one data-source record."""
    if not isinstance(record, dict):
        return None
    status = record.get("status")
    if isinstance(status, str) and status.strip():
        return status.strip().lower()
    if record.get("type") in DATA_SOURCE_LEGACY_TYPES:
        return "provided"
    return None


def data_source_is_supplied(record: Any) -> bool:
    """Return True only when a structured data-source record was actually supplied.

    ``provided`` / ``ok`` / ``available`` are explicit available statuses.
    Legacy financial-statement records without a ``status`` field are accepted
    only when they carry a recognized file/payload source type. Missing,
    ``not_requested``, ``unavailable`` and ``invalid_input`` records are never
    treated as supplied.
    """
    if not isinstance(record, dict):
        return False
    status = record.get("status")
    if isinstance(status, str) and status.strip():
        return status.strip().lower() in DATA_SOURCE_AVAILABLE_STATUSES
    return record.get("type") in DATA_SOURCE_LEGACY_TYPES


JSON_SAFE_SCALARS = (str, int, float, bool, type(None))


class ResearchAssistantError(Exception):
    """Base error with a structured, JSON-serializable representation."""

    error_type = "research_assistant_error"

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        hint: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code or self.error_type
        self.hint = hint
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": type(self).__name__,
            "code": self.code,
            "message": self.message,
            "hint": self.hint,
            "details": self.details,
        }


class InputValidationError(ResearchAssistantError):
    """Caller-supplied arguments, configuration or data are invalid."""

    error_type = "invalid_input"


class PlanValidationError(ResearchAssistantError):
    """A research plan is structurally invalid or requests an unsupported operation."""

    error_type = "invalid_plan"


class ExecutionError(ResearchAssistantError):
    """An execution step could not be completed."""

    error_type = "execution_error"


class EvidenceError(ResearchAssistantError):
    """Evidence registration or lookup received an invalid record."""

    error_type = "evidence_error"


class ResultValidationError(ResearchAssistantError):
    """A research result is not JSON-safe or fails structural validation."""

    error_type = "result_validation_error"


class ReportVerificationError(ResearchAssistantError):
    """Deterministic report verification failed before a report could be emitted."""

    error_type = "report_verification_error"


def issue(
    code: str,
    message: str,
    *,
    field: str | None = None,
    hint: str | None = None,
    details: dict[str, Any] | None = None,
    severity: str = "error",
) -> dict[str, Any]:
    """Build a structured validation or input issue record."""
    return {
        "code": code,
        "message": message,
        "field": field,
        "severity": severity,
        "hint": hint,
        "details": details or {},
    }


def is_finite_number(value: Any) -> bool:
    """Return True for finite int/float values, excluding booleans."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return math.isfinite(float(value))


def error_from_exception(
    exc: BaseException,
    *,
    fallback_code: str = "execution_error",
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Convert any upstream or local exception into a structured error record."""
    payload: dict[str, Any] = {}
    if hasattr(exc, "to_dict"):
        try:
            raw = exc.to_dict()
            if isinstance(raw, dict):
                payload = raw
        except Exception:  # pragma: no cover - defensive
            payload = {}
    error_type = str(payload.get("type") or type(exc).__name__)
    code = str(payload.get("code") or payload.get("error_type") or error_type or fallback_code)
    message = str(payload.get("message") or str(exc) or error_type)
    hint = payload.get("hint")
    details = payload.get("details") if isinstance(payload.get("details"), dict) else {}
    if context:
        details = {**details, **context}
    return {
        "type": error_type,
        "code": code,
        "message": message,
        "hint": hint if isinstance(hint, str) or hint is None else str(hint),
        "details": details,
    }


def output_summary(result: dict[str, Any]) -> dict[str, Any]:
    """Return a compact JSON-safe summary of a research result."""
    return {
        "request_id": result.get("request_id"),
        "status": result.get("status"),
        "task_type": result.get("task_type"),
        "companies": [
            item.get("ticker") if isinstance(item, dict) else item
            for item in (result.get("companies") or [])
        ],
        "evidence_count": len(result.get("evidence") or []),
        "finding_count": len(result.get("findings") or []),
    }
