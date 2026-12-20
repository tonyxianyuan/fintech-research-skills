"""Adapter that connects normalized statements to the Financial Calculator Skill.

The existing ``financial_calculator`` package (registry, conventions and
``Calculator.calculate``) is reused directly. The calculator is imported from
the active Python path, falling back to the sibling Skill's ``scripts`` folder
inside this repository. No calculator formula is duplicated here.
"""
from __future__ import annotations

import pathlib
import sys
from typing import Any

from ..models import FinancialStatementAnalyzerError


class CalculatorUnavailableError(FinancialStatementAnalyzerError):
    code = "calculator_unavailable"


def _import_calculator_module():
    try:
        import financial_calculator  # type: ignore

        return financial_calculator
    except ImportError:
        pass
    sibling = pathlib.Path(__file__).resolve().parents[4] / "financial-calculator" / "scripts"
    if sibling.is_dir():
        candidate = str(sibling)
        if candidate not in sys.path:
            sys.path.insert(0, candidate)
        import financial_calculator  # type: ignore

        return financial_calculator
    raise ImportError(
        "The 'financial_calculator' package could not be imported. Add "
        "skills/financial-calculator/scripts to PYTHONPATH."
    )


class CalculatorAdapter:
    """Thin wrapper around the Financial Calculator registry."""

    def __init__(self) -> None:
        self._module = None
        self._calculator = None
        self._error: str | None = None
        try:
            module = _import_calculator_module()
            self._calculator = module.Calculator
            self._module = module
        except Exception as exc:  # pragma: no cover - depends on environment
            self._error = str(exc)

    @property
    def available(self) -> bool:
        return self._calculator is not None

    @property
    def unavailable_reason(self) -> str | None:
        return self._error

    def has_calculation(self, name: str) -> bool:
        if self._module is None:
            return False
        return name in self._module.CALCULATIONS

    def describe(self, name: str) -> dict[str, Any]:
        if self._module is None:
            raise CalculatorUnavailableError(self._error or "financial_calculator is unavailable")
        return self._module.describe_calculation(name)

    def calculate(self, name: str, inputs: dict[str, Any]) -> dict[str, Any]:
        """Execute one registered calculation with decimal ratio conventions."""
        if self._calculator is None:
            raise CalculatorUnavailableError(self._error or "financial_calculator is unavailable")
        if not self.has_calculation(name):
            raise CalculatorUnavailableError(f"Calculation '{name}' is not registered in financial_calculator.")
        return self._calculator.calculate(name, inputs)
