"""Analysis modules for fundamentals, valuation, historical performance, risk and reporting."""
from __future__ import annotations

from .comparison import build_comparison_row, comparison_summary, detect_key_differences, format_difference, format_value
from .fundamentals import compare_fundamentals, extract_fundamentals
from .performance import analyze_price_series, compare_historical, skipped_performance
from .risk import analyze_risk, compute_beta
from .valuation import compare_valuation, compute_valuation, invalid_snapshot_valuation

__all__ = [
    "analyze_price_series",
    "analyze_risk",
    "build_comparison_row",
    "compare_fundamentals",
    "compare_historical",
    "compare_valuation",
    "comparison_summary",
    "compute_beta",
    "compute_valuation",
    "detect_key_differences",
    "extract_fundamentals",
    "format_difference",
    "format_value",
    "invalid_snapshot_valuation",
    "skipped_performance",
]
