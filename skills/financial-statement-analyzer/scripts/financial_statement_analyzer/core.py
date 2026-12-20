"""Public analyzer facade and pipeline orchestration.

Typical usage::

    from financial_statement_analyzer import FinancialStatementAnalyzer

    analyzer = FinancialStatementAnalyzer()
    result = analyzer.analyze("annual_report.pdf")

The analyzer is deterministic and contains no LLM logic. It can be used
directly from Python or through the ``scripts/analyze.py`` CLI.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import pathlib
from typing import Any

from .adapters import detect_accounting_standard, get_adapter
from .adapters.base import StandardAdapter
from .analysis.anomalies import detect_observations
from .analysis.calculator_adapter import CalculatorAdapter
from .analysis.cash_flow import compute_cash_flow_metrics
from .analysis.ratios import compute_ratios
from .analysis.report_builder import build_markdown
from .analysis.trends import compute_trends
from .models import (
    SCHEMA_VERSION,
    STATEMENT_TYPES,
    DocumentParseError,
    FinancialStatementAnalyzerError,
    InputValidationError,
    ParsedDocument,
)
from .normalization import currency as currency_mod
from .normalization import periods as periods_mod
from .normalization.field_mapping import FIELD_SPECS
from .normalization.normalizer import normalize_statement
from .normalization.validator import collect_missing_data, validate
from .parsers.base import read_document
from .parsers.statement_extractor import (
    detect_company_name,
    detect_market,
    extract_statements,
    locate_narrative_sections,
)

_BASE_LIMITATIONS = [
    "No foreign exchange conversion is performed; all values remain in the report's reporting currency.",
    "Only the primary consolidated financial statements are parsed. Notes and MD&A are located for context only and are never used to adjust extracted values.",
    "Fields are populated only from rows whose labels map to a canonical field; unmatched rows are left unmapped rather than inferred.",
    "Derived fields (for example gross profit, operating expenses, total debt, totals) are computed only from extracted fields by explicit identities and are labelled derived with their inputs and sources.",
    "Printed dashes in financial statements are treated as reported nil (zero); blank or missing values are never replaced with zero.",
    "Text-based PDF extraction relies on pypdf; image-only or scanned PDFs are rejected with an ocr_required status.",
    "Capital expenditure is defined as cash purchases of property, plant and equipment; intangible asset additions are excluded unless reported within the same line item.",
    "ROA, ROE, DuPont, asset turnover, receivables turnover and inventory turnover use average balance sheet values and are skipped when the prior comparable period balance is unavailable; ending balances are used only when the caller explicitly requests the ending-balance convention (balance_basis='ending').",
    "ROE uses parent-attributable profit and average equity attributable to owners when both are available, otherwise consolidated net income and average total equity (including NCI), and records the basis. ROA uses consolidated net income and average total assets.",
    "Periods are canonicalized latest-first independently of source column order; year-over-year comparisons require consecutive fiscal years of the same period type.",
    "Ratios are not industry-adjusted and no composite health score is produced; financial observations are deterministic signals supported by reported evidence, not conclusions of fraud, insolvency or misconduct.",
    "Financial Calculator conventions are reused for gross_margin, operating_margin, net_margin, roa, roe, current_ratio, quick_ratio, cash_ratio, debt_to_equity, debt_to_assets, equity_multiplier and interest_coverage.",
]


def _sha256(path: pathlib.Path) -> str | None:
    try:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(65536), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None


def _adapter_key_for_standard(standard: str | None) -> str:
    if not standard:
        return "generic"
    upper = standard.upper()
    if "US GAAP" in upper or upper == "GAAP":
        return "us_gaap"
    if "HKFRS" in upper or "IFRS" in upper:
        return "hkfrs_ifrs"
    if upper == "CAS":
        return "cas"
    return "generic"


class FinancialStatementAnalyzer:
    """Deterministic Financial Statement Analyzer."""

    def __init__(self, calculator: CalculatorAdapter | None = None, balance_basis: str = "average") -> None:
        if balance_basis not in ("average", "ending"):
            raise InputValidationError(
                f"balance_basis must be 'average' or 'ending', got '{balance_basis}'.",
                code="invalid_argument",
            )
        self._calculator = calculator
        self.balance_basis = balance_basis

    @property
    def calculator_adapter(self) -> CalculatorAdapter:
        if self._calculator is None:
            self._calculator = CalculatorAdapter()
        return self._calculator

    # ------------------------------------------------------------------ public
    def analyze(
        self,
        file_path: str | pathlib.Path,
        *,
        company_name: str | None = None,
        ticker: str | None = None,
        listing_market: str | None = None,
        currency: str | None = None,
        balance_basis: str | None = None,
    ) -> dict[str, Any]:
        """Analyze one financial statement file and return the structured result.

        ``company_name``, ``ticker``, ``listing_market`` and ``currency`` are
        optional explicit overrides. Ticker and exchange are never guessed from
        file names; when not provided and not present in the document they are
        reported as ``null``. ``currency`` may only fill missing statement
        currencies or match a detected currency; a conflicting override is
        rejected because no FX conversion is performed. ``balance_basis`` is
        ``"average"`` (default) or ``"ending"``.
        """
        if balance_basis is not None:
            if balance_basis not in ("average", "ending"):
                raise InputValidationError(
                    f"balance_basis must be 'average' or 'ending', got '{balance_basis}'.",
                    code="invalid_argument",
                )
        resolved_balance_basis = balance_basis or self.balance_basis
        if listing_market is not None:
            normalized_market = str(listing_market).strip().upper()
            if normalized_market not in ("US", "HK"):
                raise InputValidationError(
                    "listing_market must be 'US' or 'HK'.",
                    code="invalid_argument",
                    details={"listing_market": listing_market},
                )
            listing_market = normalized_market
        if currency is not None:
            normalized_currency = str(currency).strip().upper()
            if normalized_currency not in currency_mod.CURRENCY_CODES:
                raise InputValidationError(
                    f"Unsupported currency override '{currency}'. Supported: {', '.join(currency_mod.CURRENCY_CODES)}.",
                    code="invalid_argument",
                )
            currency = normalized_currency

        document = read_document(file_path)
        source_path = pathlib.Path(file_path)

        if document.normalized_payload is not None:
            result = self._analyze_payload(
                document,
                company_name=company_name,
                ticker=ticker,
                listing_market=listing_market,
                currency=currency,
                balance_basis=resolved_balance_basis,
            )
        else:
            result = self._analyze_parsed_document(
                document,
                source_path,
                company_name=company_name,
                ticker=ticker,
                listing_market=listing_market,
                currency=currency,
                balance_basis=resolved_balance_basis,
            )
        result["generated_at"] = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        return result

    @staticmethod
    def analyze_to_markdown(result: dict[str, Any]) -> str:
        """Render a result returned by :meth:`analyze` as a Markdown report."""
        return build_markdown(result)

    @staticmethod
    def _resolve_currencies(
        statements: dict[str, Any],
        currency_override: str | None,
        warnings: list[str],
    ) -> str | None:
        """Resolve a single reporting currency and reject conflicting overrides."""
        detected: list[str] = []
        for statement in statements.values():
            value = statement.get("currency")
            if value and value not in detected:
                detected.append(value)
        if currency_override is not None:
            conflicts = [value for value in detected if value != currency_override]
            if conflicts:
                raise InputValidationError(
                    f"Currency override '{currency_override}' conflicts with detected reporting currency "
                    f"{', '.join(conflicts)} in the statements. No foreign-exchange conversion is performed; "
                    "remove the conflicting override or supply statements in the requested currency.",
                    code="currency_override_conflict",
                    details={"provided_currency": currency_override, "detected_currencies": conflicts},
                )
            filled = False
            for statement in statements.values():
                if not statement.get("currency"):
                    statement["currency"] = currency_override
                    statement["currency_evidence"] = f"caller-supplied currency override '{currency_override}'"
                    filled = True
            if filled:
                warnings.append(
                    f"Caller-supplied currency '{currency_override}' was applied to statements without a detected "
                    "reporting currency; no foreign-exchange conversion was performed."
                )
        currencies = sorted({statement.get("currency") for statement in statements.values() if statement.get("currency")})
        if len(currencies) == 1:
            return currencies[0]
        if len(currencies) > 1:
            return None
        return currency_override

    # ----------------------------------------------------------- full pipeline
    def _analyze_parsed_document(
        self,
        document: ParsedDocument,
        source_path: pathlib.Path,
        *,
        company_name: str | None,
        ticker: str | None,
        listing_market: str | None,
        currency: str | None,
        balance_basis: str,
    ) -> dict[str, Any]:
        warnings: list[str] = []

        detected_market, market_evidence = detect_market(document)
        market = listing_market or detected_market
        if listing_market is not None and detected_market is not None and listing_market != detected_market:
            warnings.append(
                f"listing_market override '{listing_market}' differs from the document reference '{detected_market}'."
            )

        if document.pages:
            standard_info = detect_accounting_standard(document.pages)
        else:
            standard_info = detect_accounting_standard(document.full_text())
        warnings.extend(standard_info["warnings"])
        adapter: StandardAdapter = get_adapter(standard_info["adapter_key"])

        raw_statements, extraction_warnings = extract_statements(document)
        warnings.extend(extraction_warnings)
        if not raw_statements:
            raise FinancialStatementAnalyzerError(
                "No primary financial statements (income statement, balance sheet, cash flow statement) could be located in the document.",
                code="no_statements_found",
                hint="Ensure the document contains consolidated financial statements with recognizable titles and reporting-period columns.",
                details={"file_name": document.file_name, "file_format": document.file_format},
            )

        statements: dict[str, Any] = {}
        for statement_type in STATEMENT_TYPES:
            raw = raw_statements.get(statement_type)
            if raw is None:
                continue
            normalized = normalize_statement(raw, adapter)
            statements[statement_type] = normalized
            for item in normalized.get("warnings", []):
                if item not in warnings:
                    warnings.append(item)

        doc_periods = self._merge_periods(statements, warnings)
        resolved_currency = self._resolve_currencies(statements, currency, warnings)

        table_company_hint = next(
            (table.company_hint for table in document.tables if table.company_hint), None,
        ) if document.tables else None
        resolved_company = company_name or table_company_hint or detect_company_name(document, raw_statements)
        if resolved_company is None:
            warnings.append("Company name could not be determined from the document; provide it explicitly if needed.")

        unit_statement = next(iter(statements.values()))
        first_period = doc_periods[0] if doc_periods else {}
        company = {
            "name": resolved_company,
            "ticker": ticker,
            "listing_market": market,
            "listing_market_evidence": market_evidence if listing_market is None else "provided by caller",
            "accounting_standard": standard_info["accounting_standard"],
            "accounting_adapter": adapter.key,
            "accounting_standard_evidence": standard_info["evidence"],
            "reporting_currency": resolved_currency,
            "reporting_currency_name": currency_mod.CURRENCY_LABELS.get(resolved_currency) if resolved_currency else None,
            "reporting_unit": unit_statement.get("reporting_unit"),
            "unit_scale": unit_statement.get("unit_scale"),
            "fiscal_year_end": first_period.get("end_date")[5:] if first_period.get("end_date") else None,
            "standard_presentation_notes": list(adapter.presentation_notes),
            "non_comparable_metrics": list(adapter.non_comparable_metrics),
        }

        document_info = {
            "file_name": document.file_name,
            "file_format": document.file_format,
            "sha256": _sha256(source_path),
            "page_count": len(document.pages) if document.pages else None,
            "sheet_names": [table.name for table in document.tables] if document.tables else None,
            "text_extraction": document.metadata.get("text_extraction", {"available": document.text_available}),
        }

        narrative_sections = locate_narrative_sections(document)
        return self._assemble(
            document_info=document_info,
            company=company,
            statements=statements,
            periods=doc_periods,
            warnings=warnings,
            narrative_sections=narrative_sections,
            adapter=adapter,
            extra_limitations=None,
            balance_basis=balance_basis,
        )

    # ------------------------------------------------------ normalized payload
    def _analyze_payload(
        self,
        document: ParsedDocument,
        *,
        company_name: str | None,
        ticker: str | None,
        listing_market: str | None,
        currency: str | None,
        balance_basis: str,
    ) -> dict[str, Any]:
        payload = document.normalized_payload or {}
        warnings: list[str] = []
        company_payload = payload.get("company") if isinstance(payload.get("company"), dict) else {}
        statements_payload = payload.get("statements")
        if not isinstance(statements_payload, dict) or not statements_payload:
            raise InputValidationError("Normalized JSON payload requires a non-empty 'statements' object.", code="invalid_json_input")
        if currency is not None and company_payload.get("reporting_currency") and company_payload.get("reporting_currency") != currency:
            raise InputValidationError(
                f"Currency override '{currency}' conflicts with company reporting_currency "
                f"'{company_payload.get('reporting_currency')}' in the payload; no foreign-exchange conversion is performed.",
                code="currency_override_conflict",
                details={"provided_currency": currency, "payload_currency": company_payload.get("reporting_currency")},
            )

        # Periods
        periods_raw = payload.get("periods") or company_payload.get("periods")
        periods: list[dict[str, Any]] = []
        seen_ids: set[str] = set()

        def _add_period(entry: Any) -> None:
            if isinstance(entry, dict):
                period_id = entry.get("id") or (
                    periods_mod.build_period_id(int(entry["fiscal_year"]), entry.get("period_type", "annual"))
                    if entry.get("fiscal_year") is not None else None
                )
                if not period_id:
                    raise InputValidationError("Each period object needs 'id' or 'fiscal_year'.", code="invalid_json_input")
                period = {
                    "id": str(period_id),
                    "fiscal_year": entry.get("fiscal_year"),
                    "period_type": entry.get("period_type", "annual"),
                    "end_date": entry.get("end_date"),
                    "is_calendar_year": bool(entry.get("is_calendar_year", False)),
                }
            elif isinstance(entry, int):
                period = {
                    "id": f"FY{entry}", "fiscal_year": entry, "period_type": "annual",
                    "end_date": None, "is_calendar_year": False,
                }
            elif isinstance(entry, str):
                year_match = None
                digits = "".join(ch for ch in entry if ch.isdigit())
                if len(digits) == 4:
                    year_match = int(digits)
                period = {
                    "id": entry, "fiscal_year": year_match, "period_type": "annual",
                    "end_date": None, "is_calendar_year": False,
                }
            else:
                raise InputValidationError(f"Unsupported period entry: {entry!r}", code="invalid_json_input")
            if period["id"] not in seen_ids:
                seen_ids.add(period["id"])
                periods.append(period)

        if isinstance(periods_raw, list):
            for entry in periods_raw:
                _add_period(entry)

        statements: dict[str, Any] = {}
        for statement_type, raw_statement in statements_payload.items():
            if statement_type not in STATEMENT_TYPES or not isinstance(raw_statement, dict):
                warnings.append(f"Unsupported statement key '{statement_type}' in JSON payload was ignored.")
                continue
            fields_payload = raw_statement.get("fields", raw_statement.get("values"))
            if not isinstance(fields_payload, dict):
                raise InputValidationError(
                    f"JSON statement '{statement_type}' requires a 'fields' object.", code="invalid_json_input",
                )
            unit_scale = float(raw_statement.get("unit_scale", 1.0) or 1.0)
            explicit_currency = raw_statement.get("currency")
            if currency is not None and explicit_currency and explicit_currency != currency:
                raise InputValidationError(
                    f"Currency override '{currency}' conflicts with statement currency '{explicit_currency}' "
                    f"in '{statement_type}'; no foreign-exchange conversion is performed.",
                    code="currency_override_conflict",
                    details={"statement": statement_type, "provided_currency": currency, "statement_currency": explicit_currency},
                )
            statement_currency = explicit_currency or company_payload.get("reporting_currency")
            statement_period_ids = list(raw_statement.get("periods") or [])
            fields: dict[str, dict[str, Any]] = {}
            for field_name, field_raw in fields_payload.items():
                if isinstance(field_raw, dict) and "values" in field_raw:
                    values_raw = field_raw.get("values") or {}
                    status = field_raw.get("status", "provided")
                else:
                    values_raw = field_raw if isinstance(field_raw, dict) else {}
                    status = "provided"
                values: dict[str, float] = {}
                provenance: dict[str, Any] = {}
                for period_id, value in values_raw.items():
                    if value is None:
                        continue
                    values[str(period_id)] = float(value)
                    if str(period_id) not in seen_ids:
                        _add_period(str(period_id))
                    if str(period_id) not in statement_period_ids:
                        statement_period_ids.append(str(period_id))
                for period_id in values:
                    provenance[period_id] = {
                        "status": status,
                        "mapping_method": "provided_json",
                        "sources": [],
                    }
                spec = FIELD_SPECS.get(field_name)
                fields[field_name] = {
                    "label": field_raw.get("label") if isinstance(field_raw, dict) and field_raw.get("label") else (spec.label if spec else field_name),
                    "status": status,
                    "kind": spec.kind if spec else "flow",
                    "unit": "currency",
                    "description": spec.description if spec else "",
                    "values": values,
                    "provenance": provenance,
                }
            statements[statement_type] = {
                "located": True,
                "statement_type": statement_type,
                "scope": raw_statement.get("scope", "unspecified"),
                "title": raw_statement.get("title"),
                "currency": statement_currency,
                "reporting_unit": raw_statement.get("reporting_unit", "units"),
                "unit_scale": unit_scale,
                "unit_evidence": "provided_json" if raw_statement.get("unit_scale") is not None else None,
                "currency_evidence": "provided_json" if statement_currency else None,
                "periods": statement_period_ids,
                "source_pages": list(raw_statement.get("source_pages") or []),
                "source_sheets": list(raw_statement.get("source_sheets") or []),
                "fields": fields,
                "unmapped_row_count": 0,
                "unmapped_labels": [],
                "warnings": [],
            }

        if not statements:
            raise InputValidationError("Normalized JSON payload contains no supported statements.", code="invalid_json_input")
        if not periods:
            raise InputValidationError("Normalized JSON payload contains no period values.", code="invalid_json_input")

        standard_info = {
            "accounting_standard": company_payload.get("accounting_standard", "unknown") or "unknown",
            "adapter_key": None,
            "evidence": company_payload.get("accounting_standard_evidence", []),
            "warnings": [],
        }
        adapter_key = _adapter_key_for_standard(standard_info["accounting_standard"])
        standard_info["adapter_key"] = adapter_key
        adapter = get_adapter(adapter_key)
        resolved_currency = self._resolve_currencies(statements, currency, warnings)
        payload_company_currency = company_payload.get("reporting_currency")
        if resolved_currency and payload_company_currency and payload_company_currency != resolved_currency:
            warnings.append(
                f"Payload company reporting_currency '{payload_company_currency}' differs from statement currency "
                f"'{resolved_currency}'; statement-level currency was used. No FX conversion was performed."
            )
        periods = periods_mod.sort_periods_canonical(periods)
        unit_statement = next(iter(statements.values()))
        company = {
            "name": company_name or company_payload.get("name"),
            "ticker": ticker or company_payload.get("ticker"),
            "listing_market": listing_market or company_payload.get("listing_market"),
            "listing_market_evidence": "provided_json" if company_payload.get("listing_market") else None,
            "accounting_standard": standard_info["accounting_standard"],
            "accounting_adapter": adapter.key,
            "accounting_standard_evidence": standard_info["evidence"],
            "reporting_currency": resolved_currency,
            "reporting_currency_name": currency_mod.CURRENCY_LABELS.get(resolved_currency) if resolved_currency else None,
            "reporting_unit": unit_statement.get("reporting_unit"),
            "unit_scale": unit_statement.get("unit_scale"),
            "fiscal_year_end": periods[0].get("end_date")[5:] if periods and periods[0].get("end_date") else None,
            "standard_presentation_notes": list(adapter.presentation_notes),
            "non_comparable_metrics": list(adapter.non_comparable_metrics),
        }
        document_info = {
            "file_name": document.file_name,
            "file_format": document.file_format,
            "sha256": _sha256(pathlib.Path(document.source_path)) if document.source_path else None,
            "page_count": None,
            "sheet_names": None,
            "text_extraction": {"available": True, "method": "normalized_json_payload"},
        }
        return self._assemble(
            document_info=document_info,
            company=company,
            statements=statements,
            periods=periods,
            warnings=warnings,
            narrative_sections=[],
            adapter=adapter,
            extra_limitations=["Input was a pre-normalized JSON payload; extraction, mapping and provenance point to the supplied JSON rather than original filings."],
            balance_basis=balance_basis,
        )

    # ------------------------------------------------------------- shared tail
    @staticmethod
    def _merge_periods(statements: dict[str, Any], warnings: list[str]) -> list[dict[str, Any]]:
        merged: list[dict[str, Any]] = []
        by_id: dict[str, dict[str, Any]] = {}
        for statement_type in STATEMENT_TYPES:
            statement = statements.get(statement_type)
            if not statement:
                continue
            for pid in statement.get("periods", []):
                if pid not in by_id:
                    # Recover period metadata from raw periods stored on the statement period list.
                    period_meta = statement.get("period_metadata", {}).get(pid)
                    entry = {
                        "id": pid,
                        "fiscal_year": period_meta.get("fiscal_year") if period_meta else None,
                        "period_type": period_meta.get("period_type", "annual") if period_meta else "annual",
                        "end_date": period_meta.get("end_date") if period_meta else None,
                        "is_calendar_year": bool(period_meta.get("is_calendar_year")) if period_meta else False,
                        "statements": [],
                    }
                    by_id[pid] = entry
                    merged.append(entry)
                by_id[pid]["statements"].append(statement_type)

        # Period type conflicts (e.g., annual and quarterly identifiers never share an id).
        if not merged:
            warnings.append("No reporting periods were identified.")
        # Canonical order is latest fiscal year first, independent of the
        # order in which source columns were printed.
        merged = periods_mod.sort_periods_canonical(merged)
        order = [period["id"] for period in merged]
        for statement in statements.values():
            current = list(statement.get("periods") or [])
            statement["periods"] = [pid for pid in order if pid in current]
        return merged

    def _assemble(
        self,
        *,
        document_info: dict[str, Any],
        company: dict[str, Any],
        statements: dict[str, Any],
        periods: list[dict[str, Any]],
        warnings: list[str],
        narrative_sections: list[dict[str, Any]],
        adapter: StandardAdapter,
        extra_limitations: list[str] | None,
        balance_basis: str = "average",
    ) -> dict[str, Any]:
        periods = periods_mod.sort_periods_canonical(list(periods))
        order = [period["id"] for period in periods]
        for statement in statements.values():
            current = list(statement.get("periods") or [])
            if current:
                statement["periods"] = [pid for pid in order if pid in current] + [
                    pid for pid in current if pid not in order
                ]
        validation = validate(statements, periods)
        missing_data = collect_missing_data(statements, periods)
        cash_flow_metrics = compute_cash_flow_metrics(statements, periods)
        calculator = self.calculator_adapter
        if not calculator.available:
            warnings.append(f"Financial Calculator unavailable: {calculator.unavailable_reason}. Calculator-backed ratios were skipped.")
        ratios = compute_ratios(statements, periods, calculator, cash_flow_metrics, balance_basis=balance_basis)
        trends = compute_trends(statements, periods, ratios)
        observations = detect_observations(statements, periods, ratios, trends)

        limitations = list(_BASE_LIMITATIONS)
        if balance_basis == "ending":
            limitations.append(
                "Ending-balance ratio convention was explicitly requested: ROA, ROE, DuPont and turnover ratios use "
                "period-end balance sheet values rather than averages."
            )
        limitations.extend(adapter.limitations)
        if extra_limitations:
            limitations.extend(extra_limitations)
        if company.get("accounting_standard") == "unknown":
            limitations.append("Accounting standard was not identified from disclosures; standard-specific interpretation is unavailable.")

        return {
            "schema_version": SCHEMA_VERSION,
            "status": "ok",
            "document": document_info,
            "company": company,
            "periods": periods,
            "statements": statements,
            "ratios": ratios,
            "trends": trends,
            "observations": observations,
            "validation": validation,
            "missing_data": missing_data,
            "narrative_sections": narrative_sections,
            "warnings": warnings,
            "limitations": limitations,
        }


def analyze(file_path: str | pathlib.Path, **overrides: Any) -> dict[str, Any]:
    """Module-level shortcut for ``FinancialStatementAnalyzer().analyze(...)``."""
    return FinancialStatementAnalyzer().analyze(file_path, **overrides)


def analyze_to_markdown(result: dict[str, Any]) -> str:
    """Render an analysis result as the Markdown financial analysis report."""
    return build_markdown(result)


def to_json(result: dict[str, Any], *, indent: int = 2) -> str:
    """Serialize an analysis result to JSON (UTF-8 text, non-ASCII preserved)."""
    return json.dumps(result, ensure_ascii=False, indent=indent, allow_nan=False)
