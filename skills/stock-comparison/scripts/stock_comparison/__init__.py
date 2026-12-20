"""Stock Comparison Skill: offline comparison of two or more listed companies.

The package is importable and usable without an LLM or network access::

    from stock_comparison import StockComparator

    comparator = StockComparator()
    result = comparator.compare(
        companies=["AAPL", "0700.HK"],
        financial_data={"AAPL": "aapl_normalized.json", "0700.HK": "tencent_normalized.json"},
        market_data={
            "snapshots": "snapshots.csv",
            "fx_rates": [{"source_currency": "HKD", "target_currency": "USD", "rate": 0.128, "rate_date": "2025-12-31", "source": "user"}],
        },
    )
    markdown = build_markdown(result)
"""
from __future__ import annotations

from .adapters import CalculatorAdapter, FinancialAdapter
from .analysis.report_builder import build_json, build_markdown
from .core import StockComparator, compare
from .models import (
    SCHEMA_VERSION,
    SKILL_VERSION,
    STATUSES,
    DataLoadError,
    InputValidationError,
    StockComparisonError,
)
from .registry import describe_metric, get_capabilities, list_metrics

__version__ = SKILL_VERSION

__all__ = [
    "CalculatorAdapter",
    "DataLoadError",
    "FinancialAdapter",
    "InputValidationError",
    "SCHEMA_VERSION",
    "STATUSES",
    "StockComparisonError",
    "StockComparator",
    "build_json",
    "build_markdown",
    "compare",
    "describe_metric",
    "get_capabilities",
    "list_metrics",
    "__version__",
]
