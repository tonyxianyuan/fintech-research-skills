"""Financial Research Assistant: offline orchestration layer over the three financial Skills.

Typical use::

    from financial_research_assistant import FinancialResearchAssistant

    assistant = FinancialResearchAssistant()
    result = assistant.execute(research_plan, base_dir="examples/financial-research-assistant")
    markdown = assistant.generate_report(result)

The package performs no network requests, invokes no LLM and executes only
registered capabilities backed by the existing Financial Calculator, Financial
Statement Analyzer and Stock Comparison Skills.
"""
from __future__ import annotations

from .adapters import CalculatorAdapter, ComparisonAdapter, StatementAdapter
from .core import (
    FinancialResearchAssistant,
    execute,
    generate_report,
    validate_plan,
)
from .evidence import EvidenceRegistry, summarize_sources
from .executor import ResearchExecutor
from .models import (
    ANALYSIS_MODULES,
    DATA_USAGE_NOTICE,
    EXECUTION_STATUSES,
    FINDING_STATUSES,
    FINDING_TYPES,
    METRIC_STATUSES,
    MODULES,
    OUTPUT_LANGUAGES,
    REPORT_FORMATS,
    SCHEMA_VERSION,
    SKILL_NAME,
    SKILL_VERSION,
    TASK_TYPES,
    EvidenceError,
    ExecutionError,
    InputValidationError,
    PlanValidationError,
    ReportVerificationError,
    ResearchAssistantError,
    ResultValidationError,
)
from .planner import ResearchPlanner
from .registry import (
    CAPABILITIES,
    TASK_DEFINITIONS,
    get_capabilities,
    get_capability,
    get_handler,
    get_task_definition,
    list_capabilities,
    register_capability,
    register_handler,
)
from .report_builder import build_json, build_markdown
from .validator import assert_json_safe, verify_result

__version__ = SKILL_VERSION

__all__ = [
    # core API
    "FinancialResearchAssistant",
    "execute",
    "validate_plan",
    "generate_report",
    # orchestration components
    "ResearchPlanner",
    "ResearchExecutor",
    "EvidenceRegistry",
    "summarize_sources",
    # adapters
    "CalculatorAdapter",
    "StatementAdapter",
    "ComparisonAdapter",
    # registry
    "CAPABILITIES",
    "TASK_DEFINITIONS",
    "get_capabilities",
    "get_capability",
    "get_task_definition",
    "list_capabilities",
    "register_capability",
    "register_handler",
    "get_handler",
    # validation and reporting
    "verify_result",
    "assert_json_safe",
    "build_json",
    "build_markdown",
    # constants
    "SCHEMA_VERSION",
    "SKILL_NAME",
    "SKILL_VERSION",
    "TASK_TYPES",
    "EXECUTION_STATUSES",
    "METRIC_STATUSES",
    "FINDING_TYPES",
    "FINDING_STATUSES",
    "ANALYSIS_MODULES",
    "MODULES",
    "REPORT_FORMATS",
    "OUTPUT_LANGUAGES",
    "DATA_USAGE_NOTICE",
    # errors
    "ResearchAssistantError",
    "InputValidationError",
    "PlanValidationError",
    "ExecutionError",
    "EvidenceError",
    "ResultValidationError",
    "ReportVerificationError",
    "__version__",
]
