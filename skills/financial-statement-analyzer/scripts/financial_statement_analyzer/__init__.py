"""Financial Statement Analyzer: deterministic extraction, validation and analysis.

The package contains no LLM logic and can be imported and used directly::

    from financial_statement_analyzer import FinancialStatementAnalyzer

    analyzer = FinancialStatementAnalyzer()
    result = analyzer.analyze("annual_report.pdf")
    markdown = analyzer.analyze_to_markdown(result)

Supported inputs: PDF (text-based), Excel (.xlsx), CSV and JSON.
"""
from __future__ import annotations

from .core import (
    FinancialStatementAnalyzer,
    analyze,
    analyze_to_markdown,
    to_json,
)
from .models import (
    SCHEMA_VERSION,
    STATEMENT_TYPES,
    DocumentParseError,
    FinancialStatementAnalyzerError,
    InputValidationError,
    UnsupportedDocumentError,
)
from .registry import (
    RATIO_CATALOG,
    describe_fields,
    get_capabilities,
    list_ratios,
)

__version__ = "1.0.0"

__all__ = [
    "FinancialStatementAnalyzer",
    "SCHEMA_VERSION",
    "STATEMENT_TYPES",
    "RATIO_CATALOG",
    "analyze",
    "analyze_to_markdown",
    "describe_fields",
    "get_capabilities",
    "list_ratios",
    "to_json",
    "DocumentParseError",
    "FinancialStatementAnalyzerError",
    "InputValidationError",
    "UnsupportedDocumentError",
    "__version__",
]
