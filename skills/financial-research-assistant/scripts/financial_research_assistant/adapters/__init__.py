"""Thin adapters that connect the assistant to the three existing Skills.

No financial formula, parser, normalization rule or valuation convention is
reimplemented here. Adapters locate the sibling Skill packages when they are
not already on ``sys.path`` and invoke their public Python APIs.
"""
from __future__ import annotations

from .calculator_adapter import CalculatorAdapter
from .comparison_adapter import ComparisonAdapter, normalize_companies, normalize_ticker
from .statement_adapter import StatementAdapter

__all__ = [
    "CalculatorAdapter",
    "ComparisonAdapter",
    "StatementAdapter",
    "normalize_companies",
    "normalize_ticker",
]
