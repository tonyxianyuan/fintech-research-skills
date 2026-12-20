"""Adapter for the Stock Comparison Skill (and through it the Financial
Statement Analyzer and Financial Calculator).

Uses the public ``StockComparator`` API and the ticker normalization helpers;
all parsing, validation, ratio, valuation, performance and risk logic remains
inside the existing Skills.
"""
from __future__ import annotations

import copy
import pathlib
import sys
from typing import Any

from ..models import ExecutionError

_SKILLS_DIR = pathlib.Path(__file__).resolve().parents[4]


def _import_stock_comparison_module():
    try:
        import stock_comparison as module  # type: ignore

        return module
    except ImportError:
        pass
    sibling = _SKILLS_DIR / "stock-comparison" / "scripts"
    if sibling.is_dir():
        candidate = str(sibling)
        if candidate not in sys.path:
            sys.path.insert(0, candidate)
        import stock_comparison as module  # type: ignore

        return module
    raise ImportError(
        "The 'stock_comparison' package could not be imported. Add "
        "skills/stock-comparison/scripts to PYTHONPATH."
    )


class ComparisonAdapter:
    """Locates and invokes the Stock Comparison public Python API."""

    def __init__(self) -> None:
        self._module: Any = None
        self._error: str | None = None
        try:
            self._module = _import_stock_comparison_module()
        except Exception as exc:  # pragma: no cover - depends on environment
            self._error = str(exc)

    @property
    def available(self) -> bool:
        return self._module is not None

    @property
    def unavailable_reason(self) -> str | None:
        return self._error

    def _require(self) -> None:
        if self._module is None:
            raise ExecutionError(
                f"stock_comparison is unavailable: {self._error}",
                code="stock_comparison_unavailable",
                hint="Add skills/stock-comparison/scripts to PYTHONPATH or install the Skill.",
            )

    def normalize_ticker(self, ticker: Any, market: Any = None) -> dict[str, Any]:
        self._require()
        from stock_comparison.normalization.ticker import normalize_ticker as _normalize_ticker

        return copy.deepcopy(_normalize_ticker(ticker, market))

    def normalize_companies(self, companies: Any) -> list[dict[str, Any]]:
        self._require()
        from stock_comparison.normalization.ticker import normalize_companies as _normalize_companies

        return copy.deepcopy(_normalize_companies(companies))

    def describe_metric(self, name: str) -> dict[str, Any]:
        self._require()
        return copy.deepcopy(self._module.describe_metric(name))

    def get_capabilities(self) -> dict[str, Any]:
        self._require()
        return copy.deepcopy(self._module.get_capabilities())

    def compare(
        self,
        *,
        companies: list[Any],
        financial_data: dict[str, Any] | None = None,
        market_data: dict[str, Any] | None = None,
        mode: str = "auto",
        period: str | None = None,
        comparison_currency: str | None = None,
        risk_free_rate: float | None = None,
        options: dict[str, Any] | None = None,
        include_valuation: bool | None = None,
    ) -> dict[str, Any]:
        """Run one Stock Comparison and return its structured result."""
        self._require()
        comparator = self._module.StockComparator()
        kwargs: dict[str, Any] = {}
        if include_valuation is not None:
            kwargs["include_valuation"] = include_valuation
        return comparator.compare(
            companies,
            financial_data=financial_data,
            market_data=market_data,
            mode=mode,
            period=period,
            comparison_currency=comparison_currency,
            risk_free_rate=risk_free_rate,
            options=options,
            **kwargs,
        )


def normalize_ticker(ticker: Any, market: Any = None) -> dict[str, Any]:
    return ComparisonAdapter().normalize_ticker(ticker, market)


def normalize_companies(companies: Any) -> list[dict[str, Any]]:
    return ComparisonAdapter().normalize_companies(companies)
