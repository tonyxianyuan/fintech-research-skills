"""Calculation registry and unified Calculator interface.

The registry is the single source of truth for which calculations exist,
which parameters they accept, what units they use and which conventions
apply. It is designed to be consumed by other Skills (for example a
Financial Research Assistant) that need machine-readable metadata to
select and call calculations.
"""
from __future__ import annotations

import copy
from typing import Any, Mapping

from . import bond, bond_dated, corporate, portfolio, ratios, tvm, valuation
from .core import (
    RATE_UNIT_DECIMAL,
    RATE_UNIT_PERCENT,
    InputValidationError,
    percent_to_decimal,
    validate_rate_unit,
)

_MODULES = (tvm, corporate, valuation, bond, bond_dated, ratios, portfolio)

CATEGORIES = {
    "time_value_of_money": "Time Value of Money",
    "corporate_finance": "Corporate Finance",
    "investment_valuation": "Investment Valuation",
    "bond_valuation": "Bond Valuation",
    "financial_ratios": "Financial Ratios",
    "portfolio_and_risk": "Portfolio and Risk",
}

_REQUIRED_SPEC_KEYS = (
    "name",
    "category",
    "title",
    "description",
    "formula",
    "rate_convention",
    "parameters",
    "outputs",
    "assumptions",
    "primary_output",
)


def _build_registry() -> tuple[dict[str, dict], dict[str, Any]]:
    specs: dict[str, dict] = {}
    functions: dict[str, Any] = {}
    for module in _MODULES:
        for name, spec in module.SPECS.items():
            if name in specs:
                raise RuntimeError(f"Duplicate calculation name in registry: {name}")
            missing = [key for key in _REQUIRED_SPEC_KEYS if key not in spec]
            if missing:
                raise RuntimeError(f"Spec '{name}' is missing keys: {missing}")
            function = getattr(module, name, None)
            if not callable(function):
                raise RuntimeError(f"Spec '{name}' has no matching function in {module.__name__}")
            specs[name] = spec
            functions[name] = function
    return specs, functions


CALCULATIONS, _FUNCTIONS = _build_registry()


def _lookup(name: Any) -> tuple[dict, Any]:
    if not isinstance(name, str) or name not in CALCULATIONS:
        available = ", ".join(sorted(CALCULATIONS))
        raise InputValidationError(
            f"Unknown calculation: {name!r}.",
            hint=f"Use list_calculations() to see available names: {available}",
            details={"available": sorted(CALCULATIONS)},
        )
    return CALCULATIONS[name], _FUNCTIONS[name]


def list_calculations(category: str | None = None) -> list[str]:
    """Return calculation names, optionally filtered by category."""
    if category is None:
        return list(CALCULATIONS)
    if category not in CATEGORIES:
        raise InputValidationError(
            f"Unknown category: {category!r}.",
            details={"available_categories": list(CATEGORIES)},
        )
    return [name for name, spec in CALCULATIONS.items() if spec["category"] == category]


def describe_calculation(name: str) -> dict:
    """Return JSON-compatible metadata for one calculation."""
    spec, _ = _lookup(name)
    return copy.deepcopy(spec)


def list_specs(category: str | None = None) -> list[dict]:
    """Return metadata for all calculations (optionally filtered)."""
    return [describe_calculation(name) for name in list_calculations(category)]


def _convert_rates(spec: dict, params: dict, unit: str) -> None:
    if unit != RATE_UNIT_PERCENT:
        return
    for param_name, meta in spec["parameters"].items():
        if param_name not in params or params[param_name] is None:
            continue
        kind = meta.get("kind")
        if kind == "rate":
            params[param_name] = percent_to_decimal(params[param_name], name=param_name)
        elif kind == "rate_list":
            value = params[param_name]
            if not isinstance(value, (list, tuple)):
                raise InputValidationError(
                    f"Parameter '{param_name}' must be a list of numbers to apply rate_unit='percent'."
                )
            params[param_name] = [
                percent_to_decimal(item, name=f"{param_name}[{index}]") for index, item in enumerate(value)
            ]
        elif kind == "object":
            # Object parameters declare which nested keys are rates (for
            # example financial_ratios.inputs.earnings_growth_rate). Only
            # those keys are converted; amounts and multiples are untouched.
            rate_keys = meta.get("rate_keys") or ()
            value = params[param_name]
            if isinstance(value, Mapping) and rate_keys:
                converted = dict(value)
                for key in rate_keys:
                    if converted.get(key) is not None:
                        converted[key] = percent_to_decimal(converted[key], name=f"{param_name}.{key}")
                params[param_name] = converted


class Calculator:
    """Unified interface for selecting and executing calculations."""

    @staticmethod
    def list_calculations(category: str | None = None) -> list[str]:
        return list_calculations(category)

    @staticmethod
    def describe(name: str) -> dict:
        return describe_calculation(name)

    @staticmethod
    def calculate(name: str, inputs: Mapping[str, Any], *, rate_unit: str | None = None) -> dict:
        """Validate, convert units if requested, and execute a calculation.

        ``rate_unit`` is ``"decimal"`` (default) or ``"percent"``. It may
        also be supplied inside ``inputs`` as ``"rate_unit"``. Percentages
        are only converted when the caller requests it explicitly.
        """
        spec, function = _lookup(name)
        if not isinstance(inputs, Mapping):
            raise InputValidationError(
                f"inputs for '{name}' must be an object (mapping), got {type(inputs).__name__}."
            )
        params = dict(inputs)
        embedded = params.pop("rate_unit", None)
        if rate_unit is not None:
            unit = validate_rate_unit(rate_unit)
        elif embedded is not None:
            unit = validate_rate_unit(embedded)
        else:
            unit = RATE_UNIT_DECIMAL

        allowed = spec["parameters"]
        unknown = sorted(set(params) - set(allowed))
        if unknown:
            raise InputValidationError(
                f"Unknown parameter(s) for '{name}': {unknown}.",
                hint=f"Allowed parameters: {list(allowed)}",
                details={"unknown": unknown, "allowed_parameters": list(allowed)},
            )
        missing = [
            param_name
            for param_name, meta in allowed.items()
            if meta.get("required") and (param_name not in params or params[param_name] is None)
        ]
        if missing:
            raise InputValidationError(
                f"Missing required parameter(s) for '{name}': {missing}.",
                hint=f"Required: {[p for p, m in allowed.items() if m.get('required')]}; optional: {[p for p, m in allowed.items() if not m.get('required')]}",
                details={
                    "missing": missing,
                    "required_parameters": [p for p, m in allowed.items() if m.get("required")],
                    "optional_parameters": [p for p, m in allowed.items() if not m.get("required")],
                },
            )

        _convert_rates(spec, params, unit)
        envelope = function(**params)
        envelope["inputs"]["rate_unit_applied"] = unit
        if unit == RATE_UNIT_PERCENT:
            envelope["assumptions"].append(
                "Rates were supplied as percentages (rate_unit='percent') and converted to decimals by dividing by 100 before calculation."
            )
        return envelope

    @staticmethod
    def value(name: str, inputs: Mapping[str, Any], *, rate_unit: str | None = None) -> Any:
        """Return only the primary output of a calculation."""
        spec, _ = _lookup(name)
        envelope = Calculator.calculate(name, inputs, rate_unit=rate_unit)
        primary = spec.get("primary_output")
        if primary is None:
            raise InputValidationError(
                f"Calculation '{name}' has no single primary output; use calculate() and inspect result."
            )
        return envelope["result"][primary]


def calculate(name: str, inputs: Mapping[str, Any], *, rate_unit: str | None = None) -> dict:
    """Module-level shortcut for ``Calculator.calculate``."""
    return Calculator.calculate(name, inputs, rate_unit=rate_unit)
