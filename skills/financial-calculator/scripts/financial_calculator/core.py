"""Core primitives shared by all financial calculator modules.

This module contains no financial formulas. It provides:

* the structured error hierarchy;
* strict input validation helpers;
* the standard result envelope;
* explicit percentage-to-decimal conversion.

Conventions
-----------
All rates are decimals (8% = 0.08). Rates are never guessed to be
percentages: conversion only happens when the caller explicitly requests
it through ``rate_unit="percent"`` or by calling ``percent_to_decimal``.
"""
from __future__ import annotations

import math
from typing import Any, Iterable, Mapping, Sequence

RATE_UNIT_DECIMAL = "decimal"
RATE_UNIT_PERCENT = "percent"
VALID_RATE_UNITS = (RATE_UNIT_DECIMAL, RATE_UNIT_PERCENT)

_RATE_HINT = (
    "Rates are decimals (8% = 0.08). If your input is a percentage, convert "
    "it explicitly with rate_unit='percent' or percent_to_decimal()."
)


class CalculationError(Exception):
    """Base class for all errors raised by the financial calculator."""

    error_type = "calculation_error"

    def __init__(
        self,
        message: str,
        *,
        hint: str | None = None,
        details: Mapping[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.hint = hint
        self.details = dict(details) if details else {}

    def to_dict(self) -> dict:
        payload: dict[str, Any] = {"type": self.error_type, "message": self.message}
        if self.hint:
            payload["hint"] = self.hint
        if self.details:
            payload["details"] = self.details
        return payload


class InputValidationError(CalculationError):
    """A parameter is missing, has the wrong type, or is outside its domain."""

    error_type = "input_validation_error"


class UndefinedCalculationError(CalculationError):
    """The requested quantity is mathematically or financially undefined."""

    error_type = "undefined_calculation"


class ConvergenceError(CalculationError):
    """An iterative solver failed to converge to a reliable answer."""

    error_type = "convergence_error"


class AmbiguousSolutionError(CalculationError):
    """More than one solution exists and none may be presented as unique."""

    error_type = "ambiguous_solution"


# ---------------------------------------------------------------------------
# Scalar and container validation
# ---------------------------------------------------------------------------

def as_number(name: str, value: Any) -> float:
    """Return ``value`` as a finite float, rejecting booleans and strings."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InputValidationError(
            f"Parameter '{name}' must be a number, got {type(value).__name__}.",
            hint="Pass a JSON number (for example 0.08), not a string such as '8%'.",
        )
    result = float(value)
    if not math.isfinite(result):
        raise InputValidationError(f"Parameter '{name}' must be finite, got {value!r}.")
    return result


def as_int(name: str, value: Any, *, minimum: int | None = None) -> int:
    """Return ``value`` as an integer (integral floats are accepted)."""
    number = as_number(name, value)
    rounded = round(number)
    if abs(number - rounded) > 1e-9:
        raise InputValidationError(f"Parameter '{name}' must be an integer, got {value!r}.")
    result = int(rounded)
    if minimum is not None and result < minimum:
        raise InputValidationError(
            f"Parameter '{name}' must be at least {minimum}, got {result}."
        )
    return result


def as_bool(name: str, value: Any) -> bool:
    if not isinstance(value, bool):
        raise InputValidationError(
            f"Parameter '{name}' must be a boolean (true/false), got {type(value).__name__}."
        )
    return value


def as_choice(name: str, value: Any, choices: Sequence[str]) -> str:
    if not isinstance(value, str) or value not in choices:
        raise InputValidationError(
            f"Parameter '{name}' must be one of {list(choices)}, got {value!r}."
        )
    return value


def require_positive(name: str, value: Any) -> float:
    number = as_number(name, value)
    if number <= 0.0:
        raise InputValidationError(f"Parameter '{name}' must be strictly positive, got {number}.")
    return number


def require_nonnegative(name: str, value: Any) -> float:
    number = as_number(name, value)
    if number < 0.0:
        raise InputValidationError(f"Parameter '{name}' must be non-negative, got {number}.")
    return number


def require_fraction(name: str, value: Any) -> float:
    """Validate a quantity that must lie in [0, 1] (for example a tax rate)."""
    number = as_number(name, value)
    if number < 0.0 or number > 1.0:
        raise InputValidationError(
            f"Parameter '{name}' must be between 0 and 1 (decimal fraction), got {number}.",
            hint="A 30% tax rate is 0.30. " + _RATE_HINT,
        )
    return number


def require_rate(name: str, value: Any, *, greater_than: float = -1.0) -> float:
    """Validate a decimal rate.

    Rates are *not* rejected for being large: a rate of 1.5 is a valid
    150% rate where the model allows it. Only the model-specific lower
    bound is enforced (by default the rate must exceed -1, i.e. -100%).
    """
    number = as_number(name, value)
    if not number > greater_than:
        raise InputValidationError(
            f"Parameter '{name}' must be greater than {greater_than} (got {number}).",
            hint=_RATE_HINT,
        )
    return number


def as_vector(
    name: str,
    value: Any,
    *,
    min_length: int = 1,
    nonnegative: bool = False,
    allow_zero: bool = True,
) -> list[float]:
    """Validate a one-dimensional list of finite numbers."""
    if not isinstance(value, (list, tuple)):
        raise InputValidationError(
            f"Parameter '{name}' must be a list of numbers, got {type(value).__name__}."
        )
    if len(value) < min_length:
        raise InputValidationError(
            f"Parameter '{name}' must contain at least {min_length} element(s), got {len(value)}."
        )
    result = [as_number(f"{name}[{i}]", item) for i, item in enumerate(value)]
    if nonnegative:
        for i, item in enumerate(result):
            if item < 0.0 or (not allow_zero and item == 0.0):
                bound = "non-negative" if allow_zero else "strictly positive"
                raise InputValidationError(
                    f"Parameter '{name}[{i}]' must be {bound}, got {item}."
                )
    return result


def as_square_matrix(name: str, value: Any) -> list[list[float]]:
    """Validate a non-empty square matrix of finite numbers."""
    if not isinstance(value, (list, tuple)) or len(value) == 0:
        raise InputValidationError(f"Parameter '{name}' must be a non-empty square matrix.")
    size = len(value)
    matrix: list[list[float]] = []
    for i, row in enumerate(value):
        if not isinstance(row, (list, tuple)) or len(row) != size:
            raise InputValidationError(
                f"Parameter '{name}' must be square ({size}x{size}); row {i} is invalid."
            )
        matrix.append([as_number(f"{name}[{i}][{j}]", item) for j, item in enumerate(row)])
    return matrix


# ---------------------------------------------------------------------------
# Explicit percentage conversion
# ---------------------------------------------------------------------------

def percent_to_decimal(value: Any, *, name: str = "value") -> float:
    """Convert an explicitly supplied percentage (8 -> 0.08) to a decimal."""
    return as_number(name, value) / 100.0


def validate_rate_unit(rate_unit: Any) -> str:
    if rate_unit not in VALID_RATE_UNITS:
        raise InputValidationError(
            f"rate_unit must be one of {list(VALID_RATE_UNITS)}, got {rate_unit!r}."
        )
    return rate_unit


# ---------------------------------------------------------------------------
# Result envelope
# ---------------------------------------------------------------------------

def make_result(
    calculation: str,
    inputs: Mapping[str, Any],
    result: Mapping[str, Any],
    units: Mapping[str, Any],
    formula: str,
    assumptions: Iterable[str],
) -> dict:
    """Build the standard JSON-compatible result envelope."""
    return {
        "calculation": calculation,
        "inputs": dict(inputs),
        "result": dict(result),
        "units": dict(units),
        "formula": formula,
        "assumptions": list(assumptions),
    }


def safe_pow(base: float, exponent: float, *, context: str = "calculation") -> float:
    """Power with an explicit error if the result overflows a float."""
    try:
        value = base ** exponent
    except OverflowError as exc:
        raise CalculationError(
            f"Numerical overflow during {context}.",
            hint="Inputs produce magnitudes too large to represent as a float.",
        ) from exc
    if not math.isfinite(value):
        raise CalculationError(
            f"Numerical overflow during {context} (non-finite intermediate value)."
        )
    return value


def clean_float(value: float) -> float:
    """Normalise negative zero to positive zero."""
    return 0.0 if value == 0.0 else float(value)
