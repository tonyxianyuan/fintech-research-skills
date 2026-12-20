"""Adapter for the Financial Statement Analyzer Skill.

Single-company analysis reuses Stock Comparison's public ``FinancialAdapter``,
which itself invokes ``FinancialStatementAnalyzer.analyze`` for local files,
pre-normalized JSON payloads, or completed analyzer results. This module also
provides provenance lookup helpers for statement fields used by ratios and
trends.
"""
from __future__ import annotations

import copy
import pathlib
import sys
from typing import Any

from ..models import ExecutionError

_SKILLS_DIR = pathlib.Path(__file__).resolve().parents[4]

_STATEMENT_FIELD_ORDER = ("income_statement", "balance_sheet", "cash_flow")


def _import_stock_comparison_for_fsa():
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
        "The 'stock_comparison' package (and FinancialStatementAnalyzer) could not be imported. "
        "Add skills/stock-comparison/scripts and skills/financial-statement-analyzer/scripts to PYTHONPATH."
    )


class StatementAdapter:
    """Loads financial statement analysis through the existing Skills."""

    def __init__(self, *, balance_basis: str = "average") -> None:
        self.balance_basis = balance_basis
        self._module: Any = None
        self._loader: Any = None
        self._error: str | None = None
        try:
            module = _import_stock_comparison_for_fsa()
            self._module = module
            self._loader = module.FinancialAdapter(balance_basis=balance_basis)
        except Exception as exc:  # pragma: no cover - depends on environment
            self._error = str(exc)

    @property
    def available(self) -> bool:
        return self._loader is not None

    @property
    def unavailable_reason(self) -> str | None:
        return self._error

    def _require(self) -> None:
        if self._loader is None:
            raise ExecutionError(
                f"Financial Statement Analyzer adapter is unavailable: {self._error}",
                code="statement_analyzer_unavailable",
                hint="Add the sibling Skill script directories to PYTHONPATH or install the Skills.",
            )

    def analyze(
        self,
        ticker: str,
        source: Any,
        *,
        company_name: str | None = None,
        listing_market: str | None = None,
    ) -> dict[str, Any]:
        """Return ``{"analysis": fsa_result, "source": metadata}`` for one company."""
        self._require()
        return self._loader.load(
            ticker,
            source,
            company_name=company_name,
            listing_market=listing_market,
        )

    @staticmethod
    def find_field(analysis: dict[str, Any] | None, field: str) -> tuple[str, dict[str, Any]] | None:
        """Locate a normalized statement field and return ``(statement_type, entry)``."""
        if not isinstance(analysis, dict):
            return None
        statements = analysis.get("statements") or {}
        for statement_type in _STATEMENT_FIELD_ORDER:
            fields = (statements.get(statement_type) or {}).get("fields") or {}
            if field in fields and isinstance(fields[field], dict):
                return statement_type, fields[field]
        return None

    @staticmethod
    def field_value(analysis: dict[str, Any] | None, field: str, period: str) -> float | None:
        located = StatementAdapter.find_field(analysis, field)
        if located is None:
            return None
        _, entry = located
        value = (entry.get("values") or {}).get(period)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        return float(value)

    @staticmethod
    def field_incomplete(analysis: dict[str, Any] | None, field: str) -> tuple[bool, list[str]]:
        located = StatementAdapter.find_field(analysis, field)
        if located is None:
            return False, []
        _, entry = located
        incomplete = bool(entry.get("incomplete"))
        missing = [str(item) for item in (entry.get("missing_components") or [])]
        return incomplete, missing

    @staticmethod
    def provenance_sources(
        analysis: dict[str, Any] | None,
        fields: list[str] | tuple[str, ...],
        periods: list[str] | tuple[str, ...],
    ) -> list[dict[str, Any]]:
        """Collect field-level statement provenance for derived metric inputs."""
        if not isinstance(analysis, dict):
            return []
        statements = analysis.get("statements") or {}
        sources: list[dict[str, Any]] = []
        seen: set[tuple[Any, ...]] = set()
        for field in fields:
            located = StatementAdapter.find_field(analysis, field)
            if located is None:
                continue
            statement_type, field_entry = located
            statement = statements.get(statement_type) or {}
            field_values = field_entry.get("values") or {}
            field_provenance = field_entry.get("provenance") or {}
            for period in periods:
                if period not in field_values:
                    continue
                prov = field_provenance.get(period) if isinstance(field_provenance, dict) else None
                prov = prov if isinstance(prov, dict) else {}
                prov_status = prov.get("status") or field_entry.get("status")
                mapping_method = prov.get("mapping_method")
                raw_sources = prov.get("sources") if isinstance(prov.get("sources"), list) else []
                if raw_sources:
                    for raw in raw_sources:
                        if not isinstance(raw, dict):
                            continue
                        record = {
                            "statement": statement_type,
                            "field": field,
                            "period": period,
                            "page": raw.get("page"),
                            "sheet": raw.get("sheet") or ((statement.get("source_sheets") or [None])[0]),
                            "raw_label": raw.get("raw_label"),
                            "raw_value": raw.get("raw_value"),
                            "reported_value": raw.get("reported_value"),
                            "raw_unit": raw.get("raw_unit"),
                            "unit_scale": raw.get("unit_scale"),
                            "mapping_method": mapping_method,
                            "provenance": prov_status,
                            "document": (analysis.get("document") or {}).get("file_name"),
                        }
                        key = tuple(sorted((k, str(v)) for k, v in record.items()))
                        if key not in seen:
                            seen.add(key)
                            sources.append(record)
                else:
                    pages = statement.get("source_pages") or []
                    sheets = statement.get("source_sheets") or []
                    page = pages[0] if len(pages) == 1 else None
                    sheet = sheets[0] if len(sheets) == 1 else None
                    record = {
                        "statement": statement_type,
                        "field": field,
                        "period": period,
                        "page": page,
                        "sheet": sheet,
                        "raw_label": field_entry.get("label") or field,
                        "raw_value": None,
                        "reported_value": None,
                        "raw_unit": None,
                        "unit_scale": statement.get("unit_scale"),
                        "mapping_method": mapping_method,
                        "provenance": prov_status,
                        "document": (analysis.get("document") or {}).get("file_name"),
                    }
                    key = tuple(sorted((k, str(v)) for k, v in record.items()))
                    if key not in seen:
                        seen.add(key)
                        sources.append(record)
        return sources

    @staticmethod
    def statement_source_metadata(analysis: dict[str, Any]) -> dict[str, Any]:
        document = (analysis.get("document") or {}) if isinstance(analysis, dict) else {}
        return {
            "file_name": document.get("file_name"),
            "file_format": document.get("file_format"),
            "sha256": document.get("sha256"),
            "page_count": document.get("page_count"),
            "sheet_names": document.get("sheet_names"),
        }

    @staticmethod
    def copy_result(analysis: dict[str, Any]) -> dict[str, Any]:
        return copy.deepcopy(analysis)
