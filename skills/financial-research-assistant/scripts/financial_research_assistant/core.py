"""Public Python API for the Financial Research Assistant.

Exposes a reusable, LLM-free, offline interface::

    from financial_research_assistant import FinancialResearchAssistant

    assistant = FinancialResearchAssistant()
    plan = {"task_type": "financial_calculation", "calculation": "wacc", "inputs": {...}}
    result = assistant.execute(plan)
    markdown = assistant.generate_report(result)
"""
from __future__ import annotations

import pathlib
from typing import Any

from .adapters import CalculatorAdapter, ComparisonAdapter, StatementAdapter
from .executor import ResearchExecutor
from .models import (
    REPORT_FORMATS,
    ResearchAssistantError,
    SKILL_VERSION,
    InputValidationError,
)
from .planner import ResearchPlanner
from .registry import get_capabilities as _registry_capabilities
from .report_builder import build_json, build_markdown
from .validator import assert_json_safe, verify_result


class FinancialResearchAssistant:
    """Coordinates planning, deterministic execution, validation, evidence and reporting."""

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
        self.planner = ResearchPlanner(
            calculator_adapter=self.calculator,
            comparison_adapter=self.comparison,
        )
        self.executor = ResearchExecutor(
            calculator_adapter=self.calculator,
            statement_adapter=self.statements,
            comparison_adapter=self.comparison,
        )

    @property
    def version(self) -> str:
        return SKILL_VERSION

    def get_capabilities(self) -> dict[str, Any]:
        """Return registered task types, capabilities, statuses and conventions."""
        return _registry_capabilities()

    def validate_plan(
        self,
        plan: Any,
        *,
        base_dir: str | pathlib.Path | None = None,
    ) -> dict[str, Any]:
        """Validate a plan without executing it and return a structured summary."""
        return self.planner.validate(plan, base_dir=base_dir)

    def execute(
        self,
        plan: Any,
        *,
        base_dir: str | pathlib.Path | None = None,
    ) -> dict[str, Any]:
        """Validate and execute a research plan, returning a JSON-safe research result."""
        compiled = self.planner.compile(plan, base_dir=base_dir)
        result = self.executor.execute(compiled)
        result["verification"] = verify_result(result)
        assert_json_safe(result, path="result")
        return result

    def generate_report(
        self,
        result: dict[str, Any],
        *,
        format: str = "markdown",
    ) -> str:
        """Verify a structured result and return deterministic Markdown or JSON text."""
        if not isinstance(format, str) or format not in REPORT_FORMATS:
            raise InputValidationError(
                f"Unsupported report format {format!r}; use 'json' or 'markdown'.",
                code="invalid_report_format",
                details={"format": format},
            )
        if format == "json":
            return build_json(result)
        return build_markdown(result)


def execute(plan: Any, *, base_dir: str | pathlib.Path | None = None) -> dict[str, Any]:
    """Module-level shortcut for ``FinancialResearchAssistant().execute``."""
    return FinancialResearchAssistant().execute(plan, base_dir=base_dir)


def validate_plan(plan: Any, *, base_dir: str | pathlib.Path | None = None) -> dict[str, Any]:
    """Module-level shortcut for ``FinancialResearchAssistant().validate_plan``."""
    return FinancialResearchAssistant().validate_plan(plan, base_dir=base_dir)


def generate_report(result: dict[str, Any], *, format: str = "markdown") -> str:
    """Module-level shortcut for ``FinancialResearchAssistant().generate_report``."""
    return FinancialResearchAssistant().generate_report(result, format=format)
