"""Shared constants, status vocabulary and structured errors for Stock Comparison.

The package contains no LLM logic and performs no network requests. Every
calculation consumes user-supplied local data and produces plain JSON-
compatible dictionaries.
"""
from __future__ import annotations

from typing import Any

SCHEMA_VERSION = "1.0"
SKILL_NAME = "stock-comparison"
SKILL_VERSION = "1.0.0"

COMPUTED = "computed"
SKIPPED = "skipped"
INCOMPLETE = "incomplete"
NOT_COMPARABLE = "not_comparable"
INVALID_INPUT = "invalid_input"
STATUSES = (COMPUTED, SKIPPED, INCOMPLETE, NOT_COMPARABLE, INVALID_INPUT)

DISPLAY_PERCENT = "percent"
DISPLAY_MULTIPLE = "multiple"
DISPLAY_NUMBER = "number"
DISPLAY_CURRENCY = "currency"

MARKETS = ("US", "HK")

MODES = ("auto", "fundamentals", "historical_performance")

LICENSING_FIELDS = (
    "source_name",
    "source_url",
    "license_name",
    "usage_scope",
    "redistribution_allowed",
    "commercial_use_allowed",
    "license_verified",
)


class StockComparisonError(Exception):
    """Base error with a structured, JSON-serializable representation."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "comparison_error",
        hint: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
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


class InputValidationError(StockComparisonError):
    """Caller-supplied arguments, configuration or data are invalid."""

    def __init__(self, message: str, *, code: str = "invalid_input", hint: str | None = None, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code=code, hint=hint, details=details)


class DataLoadError(StockComparisonError):
    """A local input file could not be read or parsed."""

    def __init__(self, message: str, *, code: str = "data_load_error", hint: str | None = None, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code=code, hint=hint, details=details)


def issue(
    code: str,
    message: str,
    *,
    severity: str = "warning",
    scope: str | None = None,
    ticker: str | None = None,
    field: str | None = None,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a structured validation or data-quality record."""
    return {
        "code": code,
        "message": message,
        "severity": severity,
        "scope": scope,
        "ticker": ticker,
        "field": field,
        "details": details or {},
    }


def make_entry(
    status: str,
    *,
    value: float | None = None,
    reason: str | None = None,
    display: str | None = None,
    currency: str | None = None,
    formula: str | None = None,
    inputs: dict[str, Any] | None = None,
    input_fields: list[str] | None = None,
    periods_used: list[str] | None = None,
    basis: str | None = None,
    calculator: str | None = None,
    method: str | None = None,
    convention: str | None = None,
    sources: list[dict[str, Any]] | None = None,
    conversion: dict[str, Any] | None = None,
    assumptions: list[str] | None = None,
    limitations: list[str] | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Create a uniform metric entry with explicit status and provenance."""
    if status not in STATUSES:
        raise ValueError(f"Unsupported metric status: {status!r}")
    entry: dict[str, Any] = {
        "status": status,
        "value": value if status == COMPUTED else None,
        "reason": None if status == COMPUTED else (reason or "Unspecified reason."),
        "display": display,
        "currency": currency if status == COMPUTED else None,
        "formula": formula,
        "inputs": inputs or {},
        "input_fields": input_fields or [],
        "periods_used": periods_used or [],
        "basis": basis,
        "calculator": calculator,
        "method": method or ("calculator" if calculator else "direct"),
        "convention": convention,
        "sources": sources or [],
        "conversion": conversion,
        "assumptions": assumptions or [],
        "limitations": limitations or [],
    }
    if extra:
        entry.update(extra)
    return entry
