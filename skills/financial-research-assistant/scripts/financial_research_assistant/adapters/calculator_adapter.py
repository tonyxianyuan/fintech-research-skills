"""Adapter for the Financial Calculator Skill.

Wraps the public ``Calculator`` interface: discover calculations, inspect
their parameter metadata for plan validation, and execute registered
calculations without altering conventions.
"""
from __future__ import annotations

import copy
import pathlib
import sys
from typing import Any

from ..models import (
    ExecutionError,
    is_finite_number,
)

_SKILLS_DIR = pathlib.Path(__file__).resolve().parents[4]


def _import_calculator_module():
    try:
        import financial_calculator as module  # type: ignore

        return module
    except ImportError:
        pass
    sibling = _SKILLS_DIR / "financial-calculator" / "scripts"
    if sibling.is_dir():
        candidate = str(sibling)
        if candidate not in sys.path:
            sys.path.insert(0, candidate)
        import financial_calculator as module  # type: ignore

        return module
    raise ImportError(
        "The 'financial_calculator' package could not be imported. Add "
        "skills/financial-calculator/scripts to PYTHONPATH."
    )


class CalculatorAdapter:
    """Locates and invokes the Financial Calculator public API."""

    def __init__(self) -> None:
        self._module: Any = None
        self._calculator: Any = None
        self._error: str | None = None
        try:
            module = _import_calculator_module()
            self._module = module
            self._calculator = module.Calculator
        except Exception as exc:  # pragma: no cover - depends on environment
            self._error = str(exc)

    @property
    def available(self) -> bool:
        return self._calculator is not None

    @property
    def unavailable_reason(self) -> str | None:
        return self._error

    def _require(self) -> None:
        if self._calculator is None:
            raise ExecutionError(
                f"financial_calculator is unavailable: {self._error}",
                code="calculator_unavailable",
                hint="Add skills/financial-calculator/scripts to PYTHONPATH or install the Skill.",
            )

    def list_calculations(self) -> list[str]:
        self._require()
        return list(self._calculator.list_calculations())

    def describe(self, name: str) -> dict[str, Any]:
        self._require()
        return copy.deepcopy(self._calculator.describe(name))

    def validate_calculation(
        self,
        calculation: Any,
        inputs: Any,
        rate_unit: Any = None,
    ) -> dict[str, Any]:
        """Validate names, parameters and rate unit without executing the calculation."""
        self._require()
        errors: list[dict[str, Any]] = []
        missing_inputs: list[str] = []
        if not isinstance(calculation, str) or not calculation.strip():
            missing_inputs.append("calculation")
            return {"valid": False, "errors": errors, "missing_inputs": missing_inputs, "spec": None}
        if not isinstance(inputs, dict):
            if inputs is None:
                missing_inputs.append("inputs")
            else:
                errors.append({
                    "code": "invalid_inputs",
                    "message": "Plan 'inputs' must be a JSON object of calculation parameters.",
                    "field": "inputs",
                    "hint": None,
                    "details": {},
                })
            return {"valid": False, "errors": errors, "missing_inputs": missing_inputs, "spec": None}

        known = self.list_calculations()
        if calculation not in known:
            errors.append({
                "code": "unsupported_calculation",
                "message": f"Unknown Financial Calculator calculation '{calculation}'.",
                "field": "calculation",
                "hint": "Use a registered calculation name from Calculator.list_calculations().",
                "details": {"calculation": calculation},
            })
            return {"valid": False, "errors": errors, "missing_inputs": missing_inputs, "spec": None}

        spec = self.describe(calculation)
        parameters = spec.get("parameters") or {}
        unknown = sorted(set(inputs) - set(parameters))
        if unknown:
            errors.append({
                "code": "unknown_calculation_parameters",
                "message": f"Unknown parameter(s) for '{calculation}': {', '.join(unknown)}.",
                "field": "inputs",
                "hint": f"Allowed parameters: {list(parameters)}.",
                "details": {"calculation": calculation, "unknown": unknown, "allowed_parameters": list(parameters)},
            })
        for name, meta in parameters.items():
            if meta.get("required") and (name not in inputs or inputs[name] is None):
                missing_inputs.append(f"inputs.{name}")
        for name in sorted(set(inputs) - set(parameters)):
            pass  # already reported as unknown parameter error
        for name in parameters:
            if name in inputs and inputs[name] is not None:
                value = inputs[name]
                if isinstance(value, (dict, list)):
                    continue
                if not is_finite_number(value):
                    errors.append({
                        "code": "invalid_calculation_input",
                        "message": f"Parameter 'inputs.{name}' for '{calculation}' must be a finite number, boolean, list or object.",
                        "field": f"inputs.{name}",
                        "hint": None,
                        "details": {"calculation": calculation, "parameter": name},
                    })
        if rate_unit is not None and rate_unit not in ("decimal", "percent"):
            errors.append({
                "code": "invalid_rate_unit",
                "message": f"Unsupported rate_unit {rate_unit!r}; use 'decimal' or 'percent'.",
                "field": "rate_unit",
                "hint": None,
                "details": {"rate_unit": rate_unit},
            })
        valid = not errors and not missing_inputs
        return {
            "valid": valid,
            "errors": errors,
            "missing_inputs": missing_inputs,
            "spec": {
                "name": spec.get("name"),
                "category": spec.get("category"),
                "title": spec.get("title"),
                "description": spec.get("description"),
                "primary_output": spec.get("primary_output"),
                "parameters": parameters,
                "outputs": spec.get("outputs") or {},
                "formula": spec.get("formula"),
                "rate_convention": spec.get("rate_convention"),
                "assumptions": list(spec.get("assumptions") or []),
            },
        }

    def calculate(self, name: str, inputs: dict[str, Any], rate_unit: str | None = None) -> dict[str, Any]:
        """Execute one registered calculation and return its envelope unchanged."""
        self._require()
        kwargs: dict[str, Any] = {}
        if rate_unit is not None:
            kwargs["rate_unit"] = rate_unit
        return copy.deepcopy(self._calculator.calculate(name, inputs, **kwargs))
