"""Thin adapter around the Financial Calculator Skill registry.

All comparison ratios and risk statistics that already exist in the Financial
Calculator are executed through its public ``Calculator.calculate`` interface.
This module only locates the package and converts calculator exceptions into
structured skip reasons; no formula is duplicated here.
"""
from __future__ import annotations

import pathlib
import sys
from typing import Any

from ..models import StockComparisonError


def _import_calculator():
    try:
        import financial_calculator as module  # type: ignore

        return module
    except ImportError:
        pass
    scripts_root = pathlib.Path(__file__).resolve().parents[4]
    for sibling in ("financial-statement-analyzer", "financial-calculator"):
        candidate_path = scripts_root / sibling / "scripts"
        if candidate_path.is_dir():
            candidate = str(candidate_path)
            if candidate not in sys.path:
                sys.path.insert(0, candidate)
    import financial_calculator as module  # type: ignore

    return module


class CalculatorAdapter:
    """Availability-checked access to registered Financial Calculator calls."""

    def __init__(self) -> None:
        self._module = None
        self._calculator = None
        self._error: str | None = None
        try:
            module = _import_calculator()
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

    def has_calculation(self, name: str) -> bool:
        if self._module is None:
            return False
        return name in self._module.CALCULATIONS

    def calculate(self, name: str, inputs: dict[str, Any]) -> dict[str, Any]:
        if self._calculator is None:
            raise StockComparisonError(
                f"financial_calculator is unavailable: {self._error}",
                code="calculator_unavailable",
                hint="Add skills/financial-calculator/scripts to PYTHONPATH or install the Skill.",
            )
        return self._calculator.calculate(name, inputs)

    def safe_calculate(self, name: str, inputs: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
        """Return (envelope, None) on success or (None, reason) on any failure."""
        if not self.available:
            return None, f"financial_calculator is unavailable: {self._error}"
        if not self.has_calculation(name):
            return None, f"Calculation '{name}' is not registered in financial_calculator."
        try:
            return self.calculate(name, inputs), None
        except Exception as exc:
            message = getattr(exc, "message", None) or str(exc)
            return None, message or f"Calculation '{name}' failed."
