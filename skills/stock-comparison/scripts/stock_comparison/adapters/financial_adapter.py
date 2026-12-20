"""Adapter that connects Stock Comparison to the Financial Statement Analyzer.

The Financial Statement Analyzer is the single parser and normalization engine
for financial statements. This adapter only locates the package, invokes the
public analyzer API for files or pre-normalized JSON payloads, accepts an
existing analysis result unchanged, checks ticker consistency and exposes small
read helpers for normalized statement fields and provenance.
"""
from __future__ import annotations

import copy
import json
import pathlib
import sys
import tempfile
from typing import Any

from ..models import DataLoadError, InputValidationError, StockComparisonError
from ..normalization.ticker import normalize_ticker


def _import_fsa():
    try:
        import financial_statement_analyzer as module  # type: ignore

        return module
    except ImportError:
        pass
    sibling = pathlib.Path(__file__).resolve().parents[4] / "financial-statement-analyzer" / "scripts"
    if sibling.is_dir():
        candidate = str(sibling)
        if candidate not in sys.path:
            sys.path.insert(0, candidate)
        import financial_statement_analyzer as module  # type: ignore

        return module
    raise ImportError(
        "The 'financial_statement_analyzer' package could not be imported. Add "
        "skills/financial-statement-analyzer/scripts to PYTHONPATH."
    )


def _unwrap_result(analysis: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(analysis, dict):
        raise InputValidationError("Financial analysis result must be an object.", code="invalid_financial_input")
    required = ("statements", "ratios", "company", "periods")
    missing = [key for key in required if key not in analysis]
    if missing:
        raise InputValidationError(
            f"Financial analysis result is missing keys: {', '.join(missing)}.",
            code="invalid_financial_input",
        )
    return copy.deepcopy(analysis)


class FinancialAdapter:
    """Loads financial statements through the Financial Statement Analyzer."""

    def __init__(self, *, balance_basis: str = "average") -> None:
        self.balance_basis = balance_basis
        self._module = None
        self._analyzer = None
        self._error: str | None = None
        try:
            module = _import_fsa()
            self._module = module
            self._analyzer = module.FinancialStatementAnalyzer(balance_basis=balance_basis)
        except Exception as exc:  # pragma: no cover - depends on environment
            self._error = str(exc)

    @property
    def available(self) -> bool:
        return self._analyzer is not None

    @property
    def unavailable_reason(self) -> str | None:
        return self._error

    def _require(self) -> None:
        if self._analyzer is None:
            raise StockComparisonError(
                f"financial_statement_analyzer is unavailable: {self._error}",
                code="fsa_unavailable",
                hint="Add skills/financial-statement-analyzer/scripts to PYTHONPATH or install the Skill.",
            )

    def load(
        self,
        ticker: str,
        source: Any,
        *,
        company_name: str | None = None,
        listing_market: str | None = None,
    ) -> dict[str, Any]:
        """Return ``{"analysis": result, "source": metadata}`` for one company."""
        self._require()
        assert self._analyzer is not None
        source_meta: dict[str, Any]
        if isinstance(source, (str, pathlib.Path)):
            path = pathlib.Path(source)
            if not path.is_file():
                raise DataLoadError(
                    f"Financial statement file not found: {path}",
                    code="file_not_found",
                    details={"path": str(path)},
                )
            source_meta = {
                "status": "provided",
                "type": "file",
                "file_name": path.name,
                "file_format": path.suffix.lstrip(".").lower() or None,
            }
            analysis = self._analyze(path, ticker, company_name, listing_market)
            source_meta["file_format"] = analysis.get("document", {}).get("file_format", source_meta["file_format"])
            source_meta["sha256"] = analysis.get("document", {}).get("sha256")
        elif isinstance(source, dict):
            if "statements" in source and "ratios" in source:
                analysis = _unwrap_result(source)
                source_meta = {
                    "status": "provided",
                    "type": "fsa_result",
                    "file_name": (analysis.get("document") or {}).get("file_name"),
                    "file_format": (analysis.get("document") or {}).get("file_format"),
                    "sha256": (analysis.get("document") or {}).get("sha256"),
                }
            elif "statements" in source:
                # Pre-normalized Financial Statement Analyzer JSON payload:
                # reuse the analyzer's own normalization/ratio pipeline.
                with tempfile.TemporaryDirectory(prefix="stock-comparison-") as directory:
                    temp_path = pathlib.Path(directory) / "normalized_payload.json"
                    temp_path.write_text(json.dumps(source, ensure_ascii=False), encoding="utf-8")
                    analysis = self._analyze(temp_path, ticker, company_name, listing_market)
                self._preserve_field_flags(analysis, source)
                source_meta = {
                    "status": "provided",
                    "type": "normalized_payload",
                    "file_name": None,
                    "file_format": "json",
                    "sha256": None,
                }
            else:
                raise InputValidationError(
                    "financial_data entries must be a file path, a normalized Financial Statement Analyzer "
                    "JSON payload (with a 'statements' object) or a completed analyzer result.",
                    code="invalid_financial_input",
                    details={"keys": sorted(source)},
                )
        else:
            raise InputValidationError(
                "financial_data entries must be a file path, a normalized Financial Statement Analyzer "
                "JSON payload or a completed analyzer result.",
                code="invalid_financial_input",
                details={"type": type(source).__name__},
            )

        self._check_ticker(analysis, ticker)
        return {"analysis": analysis, "source": source_meta}

    def _analyze(
        self,
        path: pathlib.Path,
        ticker: str,
        company_name: str | None,
        listing_market: str | None,
    ) -> dict[str, Any]:
        assert self._analyzer is not None
        try:
            return self._analyzer.analyze(
                path,
                company_name=company_name,
                ticker=ticker,
                listing_market=listing_market,
            )
        except Exception as exc:
            upstream = exc.to_dict() if hasattr(exc, "to_dict") else {"type": type(exc).__name__, "message": str(exc)}
            raise StockComparisonError(
                f"Financial Statement Analyzer could not analyze '{path.name}' for {ticker}: "
                f"{upstream.get('message', str(exc))}",
                code=upstream.get("code") or "fsa_error",
                hint=upstream.get("hint"),
                details={"ticker": ticker, "upstream": upstream},
            ) from exc

    @staticmethod
    def _preserve_field_flags(analysis: dict[str, Any], source: dict[str, Any]) -> None:
        """Keep caller-supplied incompleteness flags that the analyzer output omits.

        Pre-normalized payloads may mark a field as ``incomplete`` (for example
        ``total_debt`` derived from only one reported component). The analyzer
        normalizes their values, but stock comparison must retain that flag so
        ratios and enterprise value are not treated as fully verified.
        """
        statements = source.get("statements")
        if not isinstance(statements, dict):
            return
        analysis_statements = analysis.get("statements") or {}
        for statement_name, raw_statement in statements.items():
            if not isinstance(raw_statement, dict):
                continue
            output_statement = analysis_statements.get(statement_name)
            if not isinstance(output_statement, dict):
                continue
            raw_fields = raw_statement.get("fields") or raw_statement.get("values")
            output_fields = output_statement.get("fields") or {}
            if not isinstance(raw_fields, dict) or not isinstance(output_fields, dict):
                continue
            for field_name, raw_field in raw_fields.items():
                if not isinstance(raw_field, dict) or not raw_field.get("incomplete"):
                    continue
                output_field = output_fields.get(field_name)
                if not isinstance(output_field, dict):
                    continue
                output_field["incomplete"] = True
                if raw_field.get("missing_components"):
                    output_field["missing_components"] = list(raw_field["missing_components"])

    @staticmethod
    def _check_ticker(analysis: dict[str, Any], ticker: str) -> None:
        company_ticker = (analysis.get("company") or {}).get("ticker")
        if not company_ticker:
            return
        try:
            normalized = normalize_ticker(company_ticker)["normalized"]
        except InputValidationError as exc:
            raise InputValidationError(
                f"Financial data ticker '{company_ticker}' is not a valid ticker and cannot be matched to '{ticker}'.",
                code="ticker_mismatch",
                details={"requested_ticker": ticker, "financial_ticker": company_ticker},
            ) from exc
        if normalized != ticker:
            raise InputValidationError(
                f"Ticker mismatch: financial data is labelled '{company_ticker}' ({normalized}) but was supplied for '{ticker}'.",
                code="ticker_mismatch",
                hint="Attach each financial dataset to its own ticker or correct the ticker metadata.",
                details={"requested_ticker": ticker, "financial_ticker": company_ticker},
            )


def get_field(analysis: dict[str, Any] | None, statement_type: str, field: str) -> dict[str, Any] | None:
    """Return a normalized statement field entry (or None when absent)."""
    if not analysis:
        return None
    statement = (analysis.get("statements") or {}).get(statement_type) or {}
    if not statement.get("located"):
        return None
    return (statement.get("fields") or {}).get(field)


def get_value(analysis: dict[str, Any] | None, statement_type: str, field: str, period_id: str) -> float | None:
    """Return a normalized field value for one period (or None when absent)."""
    entry = get_field(analysis, statement_type, field)
    if entry is None:
        return None
    value = (entry.get("values") or {}).get(period_id)
    return float(value) if value is not None else None


def field_sources(
    analysis: dict[str, Any] | None,
    statement_type: str,
    field: str,
    period_id: str,
) -> list[dict[str, Any]]:
    """Return provenance records for a normalized field value."""
    if not analysis:
        return []
    entry = get_field(analysis, statement_type, field)
    if entry is None:
        return [{
            "statement": statement_type, "field": field, "period": period_id,
            "page": None, "sheet": None, "raw_label": None, "raw_value": None, "provenance": "unavailable",
        }]
    provenance = (entry.get("provenance") or {}).get(period_id) or {}
    records: list[dict[str, Any]] = []
    for source in provenance.get("sources") or []:
        records.append({
            "statement": statement_type,
            "field": field,
            "period": period_id,
            "page": source.get("page"),
            "sheet": source.get("sheet"),
            "raw_label": source.get("raw_label"),
            "raw_value": source.get("raw_value"),
            "provenance": provenance.get("mapping_method"),
        })
    if not records:
        records.append({
            "statement": statement_type,
            "field": field,
            "period": period_id,
            "page": None,
            "sheet": None,
            "raw_label": entry.get("label"),
            "raw_value": None,
            "provenance": provenance.get("mapping_method") or ("unavailable" if not provenance else "derived"),
        })
    return records
