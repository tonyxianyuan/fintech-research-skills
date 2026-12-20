"""Deterministic research planner.

Validates JSON-compatible research plans, resolves company identifiers and
local file paths, applies task-specific defaults, detects missing inputs and
compiles ordered capability steps. Plans never name Python callables, modules,
shell commands or expressions.
"""
from __future__ import annotations

import copy
import pathlib
from typing import Any

from .adapters import CalculatorAdapter, ComparisonAdapter
from .models import (
    ANALYSIS_MODULES,
    DEFAULT_REQUEST_ID,
    FINANCIAL_REPORT_EXTENSIONS,
    FUNDAMENTAL_ANALYSIS_KEYS,
    LICENSING_FIELDS,
    LICENSING_OPTIONAL_KEYS,
    MARKET_DATA_EXTENSIONS,
    OUTPUT_LANGUAGES,
    REPORT_FORMATS,
    SKILL_VERSION,
    SUPPORTED_COMPARISON_CURRENCIES,
    TASK_TYPES,
    error_from_exception,
    is_finite_number,
    issue,
)
from .registry import TASK_DEFINITIONS
from .validator import find_json_issues

_ALLOWED_MARKET_KEYS = ("snapshots", "prices", "fx_rates", "benchmarks", "risk_free_rate", "licensing")
_ALLOWED_OPTION_KEYS = ("use_adjusted_close", "annualization_periods")
_ALLOWED_COMPANY_KEYS = ("ticker", "name", "market", "financial_report")
_BOOL_LICENSING_FIELDS = ("redistribution_allowed", "commercial_use_allowed", "license_verified")


def _plan_error(
    code: str,
    message: str,
    *,
    field: str | None = None,
    hint: str | None = None,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    merged = dict(details or {})
    if field is not None:
        merged.setdefault("field", field)
    return {
        "type": "PlanValidationError",
        "code": code,
        "message": message,
        "hint": hint,
        "details": merged,
    }


def _is_relative_to(path: pathlib.Path, base: pathlib.Path) -> bool:
    try:
        path.relative_to(base)
        return True
    except ValueError:
        return False


class ResearchPlanner:
    """Validates and compiles research plans into deterministic capability steps."""

    def __init__(
        self,
        *,
        calculator_adapter: CalculatorAdapter | None = None,
        comparison_adapter: ComparisonAdapter | None = None,
    ) -> None:
        self.calculator = calculator_adapter or CalculatorAdapter()
        self.comparison = comparison_adapter or ComparisonAdapter()

    # ------------------------------------------------------------------ public
    def compile(self, plan: Any, *, base_dir: str | pathlib.Path | None = None) -> dict[str, Any]:
        """Validate a research plan and return a compiled plan dictionary."""
        errors: list[dict[str, Any]] = []
        warnings: list[str] = []
        missing_inputs: list[str] = []
        input_issues: list[dict[str, Any]] = []
        steps: list[dict[str, Any]] = []

        if not isinstance(plan, dict):
            errors.append(_plan_error(
                "invalid_plan",
                "A research plan must be a JSON object.",
                hint="Supply a JSON object with at least 'task_type'.",
            ))
            return self._compiled(errors, warnings, missing_inputs, input_issues, steps, None, None, {}, None)
        json_issues = find_json_issues(plan, path="plan")
        if json_issues:
            for item in json_issues[:20]:
                errors.append(_plan_error(
                    "non_json_plan_value",
                    item["message"],
                    details={"path": item["path"]},
                ))
            return self._compiled(errors, warnings, missing_inputs, input_issues, steps, None, None, {}, None)

        # -------------------------------------------------------------- request id
        raw_request_id = plan.get("request_id")
        if raw_request_id is None:
            request_id = DEFAULT_REQUEST_ID
        elif (
            not isinstance(raw_request_id, str)
            or not raw_request_id.strip()
            or len(raw_request_id) > 200
            or any(ord(ch) < 32 for ch in raw_request_id)
        ):
            errors.append(_plan_error(
                "invalid_request_id",
                "request_id must be a non-empty string of at most 200 characters without control characters.",
                field="request_id",
            ))
            request_id = DEFAULT_REQUEST_ID
        else:
            request_id = raw_request_id.strip()

        # -------------------------------------------------------------- task type
        task_type = plan.get("task_type")
        if not isinstance(task_type, str) or not task_type.strip():
            errors.append(_plan_error(
                "missing_task_type",
                "Plan requires 'task_type'.",
                field="task_type",
                hint=f"Supported task types: {', '.join(TASK_TYPES)}.",
            ))
            return self._compiled(errors, warnings, missing_inputs, input_issues, steps, request_id, None, {}, None)
        task_type = task_type.strip()
        if task_type not in TASK_DEFINITIONS:
            errors.append(_plan_error(
                "unsupported_task_type",
                f"Unsupported task_type '{task_type}'.",
                field="task_type",
                hint=f"Supported task types: {', '.join(TASK_TYPES)}.",
                details={"task_type": task_type},
            ))
            return self._compiled(errors, warnings, missing_inputs, input_issues, steps, request_id, None, {}, None)
        task_def = TASK_DEFINITIONS[task_type]

        # -------------------------------------------------------------- allowed fields
        allowed_fields = set(task_def["allowed_plan_fields"])
        for key in plan:
            if key not in allowed_fields:
                errors.append(_plan_error(
                    "unsupported_plan_field",
                    f"Field '{key}' is not supported for task_type '{task_type}'.",
                    field=key,
                    hint=f"Allowed fields for {task_type}: {', '.join(task_def['allowed_plan_fields'])}.",
                    details={"field": key, "task_type": task_type},
                ))

        def add_missing(field: str, message: str, *, code: str = "missing_input", details: dict[str, Any] | None = None) -> None:
            if any(
                isinstance(err.get("details"), dict) and err.get("details", {}).get("field") == field
                for err in errors
            ):
                return
            if field not in missing_inputs:
                missing_inputs.append(field)
            if not any(item.get("field") == field for item in input_issues):
                input_issues.append(issue(code, message, field=field, details=details or {}))

        base = pathlib.Path(base_dir).resolve() if base_dir is not None else pathlib.Path.cwd().resolve()

        # -------------------------------------------------------------- output
        output_cfg_raw = plan.get("output")
        output = {"format": "json", "language": "en"}
        if output_cfg_raw is not None:
            if not isinstance(output_cfg_raw, dict):
                errors.append(_plan_error(
                    "invalid_output",
                    "Plan 'output' must be an object with optional 'format' and 'language'.",
                    field="output",
                ))
            else:
                unknown_output = sorted(set(output_cfg_raw) - {"format", "language"})
                if unknown_output:
                    errors.append(_plan_error(
                        "invalid_output",
                        f"Unknown output field(s): {', '.join(unknown_output)}.",
                        field="output",
                        hint="Allowed output fields: format, language.",
                        details={"unknown": unknown_output},
                    ))
                fmt = output_cfg_raw.get("format", "json")
                if not isinstance(fmt, str) or fmt not in REPORT_FORMATS:
                    errors.append(_plan_error(
                        "invalid_output_format",
                        f"Unsupported output format {fmt!r}; use 'json' or 'markdown'.",
                        field="output.format",
                        details={"format": fmt},
                    ))
                else:
                    output["format"] = fmt
                language = output_cfg_raw.get("language", "en")
                if not isinstance(language, str) or language not in OUTPUT_LANGUAGES:
                    errors.append(_plan_error(
                        "unsupported_language",
                        f"Unsupported output language {language!r}; only 'en' is supported.",
                        field="output.language",
                        details={"language": language},
                    ))
                else:
                    output["language"] = language

        # -------------------------------------------------------------- licensing
        def normalize_licensing(raw: Any, field: str) -> list[dict[str, Any]]:
            if raw is None:
                return []
            if isinstance(raw, dict):
                entries = [raw]
            elif isinstance(raw, list):
                entries = raw
            else:
                errors.append(_plan_error(
                    "invalid_licensing",
                    f"'{field}' must be an object or a list of licensing metadata objects.",
                    field=field,
                ))
                return []
            normalized: list[dict[str, Any]] = []
            allowed = set(LICENSING_FIELDS) | set(LICENSING_OPTIONAL_KEYS)
            for index, entry in enumerate(entries):
                entry_field = f"{field}[{index}]"
                if not isinstance(entry, dict):
                    errors.append(_plan_error(
                        "invalid_licensing",
                        f"{field}[{index}] must be an object.",
                        field=entry_field,
                    ))
                    continue
                unknown = sorted(set(entry) - allowed)
                if unknown:
                    errors.append(_plan_error(
                        "invalid_licensing",
                        f"Unknown licensing field(s) in {entry_field}: {', '.join(unknown)}.",
                        field=entry_field,
                        hint=f"Allowed licensing fields: {', '.join(('scope', 'ticker') + LICENSING_FIELDS)}.",
                        details={"unknown": unknown},
                    ))
                cleaned: dict[str, Any] = {}
                for key in ("scope", "ticker") + LICENSING_FIELDS:
                    if key not in entry or entry[key] is None:
                        continue
                    value = entry[key]
                    if key in _BOOL_LICENSING_FIELDS:
                        if not isinstance(value, bool):
                            errors.append(_plan_error(
                                "invalid_licensing_value",
                                f"Licensing field '{key}' in {entry_field} must be a boolean or null.",
                                field=f"{entry_field}.{key}",
                            ))
                            continue
                    elif not isinstance(value, str):
                        errors.append(_plan_error(
                            "invalid_licensing_value",
                            f"Licensing field '{key}' in {entry_field} must be a string or null.",
                            field=f"{entry_field}.{key}",
                        ))
                        continue
                    cleaned[key] = value
                normalized.append(cleaned)
            return normalized

        licensing_records = normalize_licensing(plan.get("licensing"), "licensing")

        # -------------------------------------------------------------- market_data
        market_raw = plan.get("market_data")
        market_resolved: dict[str, Any] = {}
        market_risk_free: Any = None
        market_has_prices = False
        market_has_snapshots = False

        def resolve_path(value: Any, *, field: str, allowed_extensions: tuple[str, ...]) -> str | None:
            if not isinstance(value, str) or not value.strip():
                errors.append(_plan_error(
                    "invalid_file_path",
                    f"'{field}' must be a non-empty local file path string.",
                    field=field,
                ))
                return None
            text = value.strip()
            if "\x00" in text or "://" in text or any(ord(ch) < 32 for ch in text):
                errors.append(_plan_error(
                    "invalid_file_path",
                    f"'{field}' must be a local file path without control characters or URLs.",
                    field=field,
                    details={"value": text},
                ))
                return None
            path = pathlib.Path(text)
            try:
                resolved = (base / path).resolve() if not path.is_absolute() else path.resolve()
            except OSError as exc:
                errors.append(_plan_error(
                    "invalid_file_path",
                    f"Could not resolve path for '{field}': {exc}",
                    field=field,
                ))
                return None
            if not _is_relative_to(resolved, base):
                errors.append(_plan_error(
                    "path_outside_base_dir",
                    f"Path for '{field}' resolves outside the allowed base directory.",
                    field=field,
                    hint="Place input files inside the configuration directory or pass an explicit base_dir.",
                    details={"field": field},
                ))
                return None
            suffix = resolved.suffix.lower()
            if suffix not in allowed_extensions:
                errors.append(_plan_error(
                    "unsupported_file_type",
                    f"Unsupported file extension for '{field}': '{suffix or '(none)'}'.",
                    field=field,
                    hint=f"Allowed extensions: {', '.join(allowed_extensions)}.",
                    details={"field": field, "extension": suffix},
                ))
                return None
            if not resolved.exists():
                add_missing(
                    field,
                    f"Local input file not found for '{field}': {resolved.name}.",
                    code="file_not_found",
                    details={"field": field, "path": str(resolved)},
                )
                return None
            if not resolved.is_file():
                errors.append(_plan_error(
                    "invalid_file_path",
                    f"Path for '{field}' is not a regular file.",
                    field=field,
                ))
                return None
            return str(resolved)

        if market_raw is not None:
            if not isinstance(market_raw, dict):
                errors.append(_plan_error(
                    "invalid_market_data",
                    "Plan 'market_data' must be an object.",
                    field="market_data",
                ))
            else:
                unknown_market = sorted(set(market_raw) - set(_ALLOWED_MARKET_KEYS))
                if unknown_market:
                    errors.append(_plan_error(
                        "invalid_market_data",
                        f"Unknown market_data key(s): {', '.join(unknown_market)}.",
                        field="market_data",
                        hint=f"Allowed keys: {', '.join(_ALLOWED_MARKET_KEYS)}.",
                        details={"unknown": unknown_market},
                    ))

                if "snapshots" in market_raw and market_raw["snapshots"] is not None:
                    raw_snapshots = market_raw["snapshots"]
                    if isinstance(raw_snapshots, str):
                        resolved_snapshots = resolve_path(
                            raw_snapshots,
                            field="market_data.snapshots",
                            allowed_extensions=MARKET_DATA_EXTENSIONS,
                        )
                        if resolved_snapshots is not None:
                            market_resolved["snapshots"] = resolved_snapshots
                            market_has_snapshots = True
                    elif isinstance(raw_snapshots, (dict, list)):
                        market_resolved["snapshots"] = copy.deepcopy(raw_snapshots)
                        market_has_snapshots = bool(raw_snapshots)
                    else:
                        errors.append(_plan_error(
                            "invalid_market_data",
                            "market_data.snapshots must be a local file path, object or list.",
                            field="market_data.snapshots",
                        ))

                def resolve_source_mapping(raw_mapping: Any, name: str) -> dict[str, Any] | None:
                    field = f"market_data.{name}"
                    if not isinstance(raw_mapping, dict) or not raw_mapping:
                        errors.append(_plan_error(
                            "invalid_market_data",
                            f"'{field}' must be a non-empty mapping of ticker to local price data or path.",
                            field=field,
                        ))
                        return None
                    resolved_mapping: dict[str, Any] = {}
                    claimed: dict[str, str] = {}
                    for raw_key, raw_source in raw_mapping.items():
                        if not isinstance(raw_key, str) or not raw_key.strip():
                            errors.append(_plan_error(
                                "invalid_market_data",
                                f"{field} keys must be non-empty ticker strings.",
                                field=field,
                            ))
                            continue
                        try:
                            ticker_info = self.comparison.normalize_ticker(raw_key)
                        except Exception as exc:
                            upstream = error_from_exception(exc, fallback_code="invalid_ticker")
                            errors.append(_plan_error(
                                "invalid_market_data",
                                f"{field} key '{raw_key}' is not a valid ticker: {upstream['message']}",
                                field=f"{field}.{raw_key}",
                                details={"ticker": raw_key, "upstream": upstream},
                            ))
                            continue
                        ticker = ticker_info["normalized"]
                        if ticker in resolved_mapping or ticker in claimed.values():
                            errors.append(_plan_error(
                                "duplicate_data_mapping",
                                f"Duplicate {field} entries for ticker '{ticker}'.",
                                field=f"{field}.{ticker}",
                                details={"ticker": ticker},
                            ))
                            continue
                        field_key = f"{field}.{ticker}"
                        if isinstance(raw_source, str):
                            resolved_source = resolve_path(
                                raw_source,
                                field=field_key,
                                allowed_extensions=MARKET_DATA_EXTENSIONS,
                            )
                            if resolved_source is None:
                                claimed[raw_key] = ticker
                                continue
                            resolved_mapping[ticker] = resolved_source
                        elif isinstance(raw_source, (list, dict)):
                            resolved_mapping[ticker] = copy.deepcopy(raw_source)
                        else:
                            errors.append(_plan_error(
                                "invalid_market_data",
                                f"'{field_key}' must be a local file path, list of rows or JSON object.",
                                field=field_key,
                            ))
                            claimed[raw_key] = ticker
                            continue
                        claimed[raw_key] = ticker
                    return resolved_mapping

                if "prices" in market_raw and market_raw["prices"] is not None:
                    resolved_prices = resolve_source_mapping(market_raw["prices"], "prices")
                    if resolved_prices is not None:
                        market_resolved["prices"] = resolved_prices
                        market_has_prices = bool(resolved_prices)

                if "benchmarks" in market_raw and market_raw["benchmarks"] is not None:
                    resolved_benchmarks = resolve_source_mapping(market_raw["benchmarks"], "benchmarks")
                    if resolved_benchmarks is not None:
                        market_resolved["benchmarks"] = resolved_benchmarks

                if "fx_rates" in market_raw and market_raw["fx_rates"] is not None:
                    raw_fx = market_raw["fx_rates"]
                    if not isinstance(raw_fx, list):
                        errors.append(_plan_error(
                            "invalid_market_data",
                            "market_data.fx_rates must be a list of explicit user-supplied FX records.",
                            field="market_data.fx_rates",
                        ))
                    else:
                        for fx_index, fx_record in enumerate(raw_fx):
                            if not isinstance(fx_record, dict):
                                errors.append(_plan_error(
                                    "invalid_market_data",
                                    f"market_data.fx_rates[{fx_index}] must be an object.",
                                    field=f"market_data.fx_rates[{fx_index}]",
                                ))
                        market_resolved["fx_rates"] = copy.deepcopy(raw_fx)

                if "risk_free_rate" in market_raw and market_raw["risk_free_rate"] is not None:
                    market_risk_free = market_raw["risk_free_rate"]

                if "licensing" in market_raw and market_raw["licensing"] is not None:
                    market_licensing = normalize_licensing(market_raw["licensing"], "market_data.licensing")
                    licensing_records.extend(market_licensing)

        # -------------------------------------------------------------- options / period / currency / rate
        options = None
        raw_options = plan.get("options")
        if raw_options is not None:
            if not isinstance(raw_options, dict):
                errors.append(_plan_error("invalid_options", "Plan 'options' must be an object.", field="options"))
            else:
                unknown_options = sorted(set(raw_options) - set(_ALLOWED_OPTION_KEYS))
                if unknown_options:
                    errors.append(_plan_error(
                        "invalid_options",
                        f"Unknown option(s): {', '.join(unknown_options)}.",
                        field="options",
                        hint=f"Allowed options: {', '.join(_ALLOWED_OPTION_KEYS)}.",
                        details={"unknown": unknown_options},
                    ))
                resolved_options: dict[str, Any] = {}
                if "use_adjusted_close" in raw_options:
                    if not isinstance(raw_options["use_adjusted_close"], bool):
                        errors.append(_plan_error(
                            "invalid_options",
                            "options.use_adjusted_close must be a boolean.",
                            field="options.use_adjusted_close",
                        ))
                    else:
                        resolved_options["use_adjusted_close"] = raw_options["use_adjusted_close"]
                if "annualization_periods" in raw_options:
                    value = raw_options["annualization_periods"]
                    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                        errors.append(_plan_error(
                            "invalid_options",
                            "options.annualization_periods must be a positive integer.",
                            field="options.annualization_periods",
                        ))
                    else:
                        resolved_options["annualization_periods"] = value
                options = resolved_options

        period = plan.get("period")
        if period is not None:
            if not isinstance(period, str) or not period.strip():
                errors.append(_plan_error("invalid_period", "Plan 'period' must be a non-empty string.", field="period"))
                period = None
            else:
                period = period.strip()

        comparison_currency = plan.get("comparison_currency")
        if comparison_currency is not None:
            if not isinstance(comparison_currency, str) or comparison_currency.strip().upper() not in SUPPORTED_COMPARISON_CURRENCIES:
                errors.append(_plan_error(
                    "invalid_comparison_currency",
                    f"Unsupported comparison_currency {comparison_currency!r}.",
                    field="comparison_currency",
                    hint=f"Supported currencies: {', '.join(SUPPORTED_COMPARISON_CURRENCIES)}.",
                    details={"comparison_currency": comparison_currency},
                ))
                comparison_currency = None
            else:
                comparison_currency = comparison_currency.strip().upper()

        top_risk_free = plan.get("risk_free_rate")
        if top_risk_free is not None and not is_finite_number(top_risk_free):
            errors.append(_plan_error(
                "invalid_risk_free_rate",
                "risk_free_rate must be a finite decimal number (for example 0.04 for 4%).",
                field="risk_free_rate",
            ))
            top_risk_free = None
        if market_risk_free is not None and not is_finite_number(market_risk_free):
            errors.append(_plan_error(
                "invalid_risk_free_rate",
                "market_data.risk_free_rate must be a finite decimal number (for example 0.04 for 4%).",
                field="market_data.risk_free_rate",
            ))
            market_risk_free = None
        risk_free_rate: float | None = None
        if top_risk_free is not None and market_risk_free is not None:
            if abs(float(top_risk_free) - float(market_risk_free)) > 1e-12:
                errors.append(_plan_error(
                    "conflicting_risk_free_rate",
                    "risk_free_rate is supplied with different values at the top level and inside market_data.",
                    field="risk_free_rate",
                ))
            risk_free_rate = float(top_risk_free)
        elif top_risk_free is not None:
            risk_free_rate = float(top_risk_free)
        elif market_risk_free is not None:
            risk_free_rate = float(market_risk_free)

        # -------------------------------------------------------------- companies
        normalized_companies: list[dict[str, Any]] = []
        company_scope = task_def["company_scope"]
        raw_companies = plan.get("companies")
        can_proceed_with_companies = True
        if company_scope != "none":
            if raw_companies is None or (isinstance(raw_companies, list) and not raw_companies):
                add_missing("companies", "Plan requires a non-empty 'companies' list.", details={"task_type": task_type})
                can_proceed_with_companies = False
            elif not isinstance(raw_companies, list):
                errors.append(_plan_error(
                    "invalid_companies",
                    "Plan 'companies' must be a list of ticker strings or company objects.",
                    field="companies",
                ))
                can_proceed_with_companies = False
            else:
                if company_scope == "one" and len(raw_companies) > 1:
                    errors.append(_plan_error(
                        "invalid_company_count",
                        "Task 'company_analysis' accepts exactly one company.",
                        field="companies",
                        hint="Use company_comparison or comprehensive_research for multiple companies.",
                        details={"company_count": len(raw_companies)},
                    ))
                if company_scope == "many" and len(raw_companies) < 2:
                    add_missing(
                        "companies (at least two tickers required)",
                        "At least two distinct companies are required for this research task.",
                        details={"task_type": task_type, "company_count": len(raw_companies)},
                    )
                    can_proceed_with_companies = False
                seen_tickers: dict[str, int] = {}
                for index, item in enumerate(raw_companies):
                    field_prefix = f"companies[{index}]"
                    if isinstance(item, str):
                        raw_entry: dict[str, Any] = {"ticker": item}
                    elif isinstance(item, dict):
                        unknown_company = sorted(set(item) - set(_ALLOWED_COMPANY_KEYS))
                        if unknown_company:
                            errors.append(_plan_error(
                                "invalid_company_entry",
                                f"{field_prefix} has unsupported field(s): {', '.join(unknown_company)}.",
                                field=field_prefix,
                                hint=f"Allowed company fields: {', '.join(_ALLOWED_COMPANY_KEYS)}.",
                                details={"unknown": unknown_company},
                            ))
                        raw_entry = item
                    else:
                        errors.append(_plan_error(
                            "invalid_company_entry",
                            f"{field_prefix} must be a ticker string or an object with 'ticker'.",
                            field=field_prefix,
                        ))
                        continue
                    if "ticker" not in raw_entry or not isinstance(raw_entry.get("ticker"), str) or not raw_entry["ticker"].strip():
                        errors.append(_plan_error(
                            "missing_company_ticker",
                            f"{field_prefix} requires a non-empty string 'ticker'.",
                            field=f"{field_prefix}.ticker",
                        ))
                        continue
                    raw_ticker = raw_entry["ticker"].strip()
                    raw_market = raw_entry.get("market")
                    market_value: str | None = None
                    if raw_market is not None:
                        if not isinstance(raw_market, str) or raw_market.strip().upper() not in ("US", "HK"):
                            errors.append(_plan_error(
                                "invalid_company_market",
                                f"{field_prefix}.market must be 'US' or 'HK'.",
                                field=f"{field_prefix}.market",
                            ))
                        else:
                            market_value = raw_market.strip().upper()
                    raw_name = raw_entry.get("name")
                    name_value: str | None = None
                    if raw_name is not None:
                        if not isinstance(raw_name, str):
                            errors.append(_plan_error(
                                "invalid_company_name",
                                f"{field_prefix}.name must be a string.",
                                field=f"{field_prefix}.name",
                            ))
                        else:
                            name_value = raw_name.strip() or None
                    try:
                        ticker_info = self.comparison.normalize_ticker(raw_ticker, market_value)
                    except Exception as exc:
                        upstream = error_from_exception(exc, fallback_code="invalid_ticker")
                        errors.append(_plan_error(
                            "invalid_ticker",
                            f"Invalid company ticker '{raw_ticker}': {upstream['message']}",
                            field=f"{field_prefix}.ticker",
                            hint="Use a US symbol (for example AAPL) or an unambiguous Hong Kong code (for example 0700.HK).",
                            details={"ticker": raw_ticker, "upstream": upstream},
                        ))
                        continue
                    ticker = ticker_info["normalized"]
                    if ticker in seen_tickers:
                        errors.append(_plan_error(
                            "duplicate_company",
                            f"Duplicate company '{ticker}' in plan (entries {seen_tickers[ticker]} and {index}).",
                            field=f"{field_prefix}.ticker",
                            details={"ticker": ticker},
                        ))
                        continue
                    seen_tickers[ticker] = index
                    resolved_market = market_value or ticker_info.get("market")

                    raw_report = raw_entry.get("financial_report")
                    resolved_report: Any = None
                    if raw_report is not None:
                        report_field = f"{field_prefix}.financial_report"
                        if isinstance(raw_report, str):
                            resolved_report = resolve_path(
                                raw_report,
                                field=report_field,
                                allowed_extensions=FINANCIAL_REPORT_EXTENSIONS,
                            )
                        elif isinstance(raw_report, dict):
                            if "statements" not in raw_report:
                                errors.append(_plan_error(
                                    "invalid_financial_report",
                                    f"{report_field} object must be a normalized Financial Statement Analyzer payload or completed analyzer result with a 'statements' object.",
                                    field=report_field,
                                ))
                            else:
                                resolved_report = copy.deepcopy(raw_report)
                        else:
                            errors.append(_plan_error(
                                "invalid_financial_report",
                                f"{report_field} must be a local file path string or a JSON-compatible payload object.",
                                field=report_field,
                            ))
                    normalized_companies.append({
                        "ticker": ticker,
                        "original_ticker": ticker_info.get("original", raw_ticker),
                        "market": resolved_market,
                        "name": name_value,
                        "financial_report": resolved_report,
                        "has_financial_report": resolved_report is not None,
                    })
        else:
            if raw_companies not in (None, []):
                # already reported as an unsupported plan field
                pass

        # -------------------------------------------------------------- calculation task
        calculation: str | None = None
        calculation_inputs: dict[str, Any] | None = None
        rate_unit: str | None = None
        analysis_flags: dict[str, bool] = {}
        if task_type == "financial_calculation":
            raw_calculation = plan.get("calculation")
            if raw_calculation is None:
                add_missing("calculation", "Plan requires 'calculation' for task 'financial_calculation'.")
            elif not isinstance(raw_calculation, str) or not raw_calculation.strip():
                errors.append(_plan_error(
                    "invalid_calculation",
                    "Plan 'calculation' must be a non-empty registered calculation name.",
                    field="calculation",
                ))
            else:
                calculation = raw_calculation.strip()
            raw_inputs = plan.get("inputs")
            if raw_inputs is None:
                add_missing("inputs", "Plan requires 'inputs' for task 'financial_calculation'.")
            elif not isinstance(raw_inputs, dict):
                errors.append(_plan_error(
                    "invalid_inputs",
                    "Plan 'inputs' must be a JSON object of calculation parameters.",
                    field="inputs",
                ))
            else:
                calculation_inputs = copy.deepcopy(raw_inputs)
            raw_rate_unit = plan.get("rate_unit")
            if raw_rate_unit is not None and raw_rate_unit not in ("decimal", "percent"):
                errors.append(_plan_error(
                    "invalid_rate_unit",
                    f"Unsupported rate_unit {raw_rate_unit!r}; use 'decimal' or 'percent'.",
                    field="rate_unit",
                ))
            elif raw_rate_unit is not None:
                rate_unit = raw_rate_unit

            calc_validation: dict[str, Any] | None = None
            if calculation is not None and calculation_inputs is not None and rate_unit != "invalid":
                try:
                    calc_validation = self.calculator.validate_calculation(calculation, calculation_inputs, rate_unit)
                except Exception as exc:
                    upstream = error_from_exception(exc, fallback_code="calculator_unavailable")
                    errors.append(_plan_error(
                        "calculator_unavailable",
                        upstream["message"],
                        field="calculation",
                        hint=upstream.get("hint"),
                        details={"upstream": upstream},
                    ))
            if calc_validation is not None:
                for item in calc_validation.get("errors") or []:
                    errors.append(_plan_error(
                        item.get("code", "invalid_calculation_input"),
                        item.get("message", "Invalid calculation input."),
                        field=item.get("field"),
                        hint=item.get("hint"),
                        details=item.get("details"),
                    ))
                for missing_field in calc_validation.get("missing_inputs") or []:
                    if missing_field == "calculation":
                        add_missing("calculation", "Plan requires 'calculation' for task 'financial_calculation'.")
                    elif missing_field == "inputs":
                        add_missing("inputs", "Plan requires 'inputs' for task 'financial_calculation'.")
                    else:
                        parameter = missing_field.split(".", 1)[-1]
                        add_missing(
                            missing_field,
                            f"Calculation '{calculation}' requires input parameter '{parameter}'.",
                            details={"calculation": calculation, "parameter": parameter},
                        )
            module_missing = [
                field_name for field_name in ("calculation", "inputs")
                if field_name in missing_inputs
            ] + [
                field_name for field_name in missing_inputs if field_name.startswith("inputs.")
            ]
            calc_module_missing: list[str] = []
            for field_name in module_missing:
                if field_name not in calc_module_missing:
                    calc_module_missing.append(field_name)
            steps.append({
                "step_id": "S1",
                "capability": "calculate_financial_metric",
                "depends_on": [],
                "modules": [{"module": "financial_calculation", "missing_inputs": calc_module_missing}],
            })
        elif not can_proceed_with_companies:
            analysis_flags = {}
        else:
            raw_analysis = plan.get("analysis")
            task_analysis_keys = list(task_def["analysis_keys"])
            if raw_analysis is not None:
                if not isinstance(raw_analysis, dict):
                    errors.append(_plan_error("invalid_analysis", "Plan 'analysis' must be an object of boolean flags.", field="analysis"))
                else:
                    for key in raw_analysis:
                        if key not in task_analysis_keys:
                            errors.append(_plan_error(
                                "unsupported_analysis_module",
                                f"Analysis module '{key}' is not supported for task_type '{task_type}'.",
                                field=f"analysis.{key}",
                                hint=f"Supported analysis keys for {task_type}: {', '.join(task_analysis_keys) if task_analysis_keys else '(none)'}.",
                                details={"analysis_key": key, "task_type": task_type},
                            ))
                    for key in task_analysis_keys:
                        if key in raw_analysis:
                            value = raw_analysis[key]
                            if not isinstance(value, bool):
                                errors.append(_plan_error(
                                    "invalid_analysis_value",
                                    f"analysis.{key} must be a boolean.",
                                    field=f"analysis.{key}",
                                ))
                            else:
                                analysis_flags[key] = value
                        else:
                            analysis_flags[key] = False
                    if not any(analysis_flags.get(key) for key in task_analysis_keys) and not any(
                        item.get("field", "").startswith("analysis.") for item in errors
                    ):
                        errors.append(_plan_error(
                            "empty_analysis_selection",
                            "At least one analysis module must be enabled in 'analysis'.",
                            field="analysis",
                        ))
            else:
                if task_type == "company_analysis":
                    analysis_flags = {key: True for key in FUNDAMENTAL_ANALYSIS_KEYS}
                elif task_type == "historical_performance":
                    analysis_flags = {"historical_performance": True, "risk": True}
                elif task_type in ("company_comparison", "comprehensive_research"):
                    analysis_flags = {key: False for key in task_analysis_keys}
                    all_reports = (
                        len(normalized_companies) >= 2
                        and all(company["has_financial_report"] for company in normalized_companies)
                    )
                    prices_map = market_resolved.get("prices") if isinstance(market_resolved.get("prices"), dict) else {}
                    prices_complete = bool(prices_map) and all(
                        company["ticker"] in prices_map for company in normalized_companies
                    )
                    if all_reports:
                        for key in FUNDAMENTAL_ANALYSIS_KEYS:
                            analysis_flags[key] = True
                        if market_has_snapshots:
                            analysis_flags["valuation"] = True
                    if prices_complete:
                        analysis_flags["historical_performance"] = True
                        analysis_flags["risk"] = True
                    if not all_reports and normalized_companies and len(normalized_companies) >= 2:
                        missing_names = [c["ticker"] for c in normalized_companies if not c["has_financial_report"]]
                        if missing_names and (prices_complete or market_has_snapshots):
                            warnings.append(
                                "Financial reports were not supplied for all companies ("
                                + ", ".join(missing_names)
                                + "); fundamental and valuation analysis were not enabled by default."
                            )
                    if not any(analysis_flags.values()):
                        # Record missing critical inputs so the workflow can report needs_input.
                        if normalized_companies:
                            for index, company in enumerate(normalized_companies):
                                if not company["has_financial_report"]:
                                    field_name = f"companies[{index}].financial_report"
                                    add_missing(
                                        field_name,
                                        f"Financial report for {company['ticker']} was not supplied.",
                                        details={"ticker": company["ticker"]},
                                    )
                        if not prices_map:
                            add_missing(
                                "market_data.prices",
                                "Historical price data is required for market performance analysis.",
                            )
                        if not market_has_snapshots and all_reports:
                            add_missing(
                                "market_data.snapshots",
                                "Market snapshots are required for valuation analysis.",
                            )
                else:
                    analysis_flags = {}

            if task_type == "company_analysis":
                if normalized_companies:
                    company = normalized_companies[0]
                    report_field = "companies[0].financial_report"
                    if not company["has_financial_report"]:
                        add_missing(
                            report_field,
                            f"Financial report for {company['ticker']} is required for company_analysis.",
                            details={"ticker": company["ticker"]},
                        )
                    module_missing = [report_field] if not company["has_financial_report"] else []
                else:
                    module_missing = ["companies"] if "companies" in missing_inputs else []
                steps.append({
                    "step_id": "S1",
                    "capability": "analyze_financial_statements",
                    "depends_on": [],
                    "modules": [{"module": "financial_analysis", "missing_inputs": module_missing}],
                })
            else:
                # ------------------------------------------------ comparison / performance steps
                report_missing_by_index = {
                    index: f"companies[{index}].financial_report"
                    for index, company in enumerate(normalized_companies)
                    if not company["has_financial_report"]
                }
                prices_map = market_resolved.get("prices") if isinstance(market_resolved.get("prices"), dict) else {}

                compare_modules: list[dict[str, Any]] = []
                fundamental_requested = any(analysis_flags.get(key) for key in FUNDAMENTAL_ANALYSIS_KEYS)
                valuation_requested = bool(analysis_flags.get("valuation"))
                if fundamental_requested or valuation_requested:
                    base_missing: list[str] = []
                    for index, company in enumerate(normalized_companies):
                        if not company["has_financial_report"]:
                            field_name = report_missing_by_index[index]
                            add_missing(
                                field_name,
                                f"Financial report for {company['ticker']} is required for fundamental or valuation analysis.",
                                details={"ticker": company["ticker"]},
                            )
                            base_missing.append(field_name)
                    if fundamental_requested:
                        compare_modules.append({
                            "module": "financial_analysis",
                            "missing_inputs": list(base_missing),
                        })
                    if valuation_requested:
                        valuation_missing = list(base_missing)
                        if not market_has_snapshots:
                            add_missing(
                                "market_data.snapshots",
                                "Market snapshots are required for valuation analysis.",
                            )
                            valuation_missing.append("market_data.snapshots")
                        elif "market_data.snapshots" in missing_inputs:
                            valuation_missing.append("market_data.snapshots")
                        compare_modules.append({
                            "module": "valuation_analysis",
                            "missing_inputs": valuation_missing,
                        })
                    if compare_modules:
                        steps.append({
                            "step_id": f"S{len(steps) + 1}",
                            "capability": "compare_companies",
                            "depends_on": [],
                            "modules": compare_modules,
                        })

                performance_requested = bool(
                    analysis_flags.get("historical_performance") or analysis_flags.get("risk")
                )
                if performance_requested:
                    performance_missing: list[str] = []
                    if not prices_map:
                        if "market_data.prices" not in missing_inputs:
                            add_missing(
                                "market_data.prices",
                                "Historical price series is required for market performance analysis.",
                            )
                        performance_missing.append("market_data.prices")
                    else:
                        for index, company in enumerate(normalized_companies):
                            ticker = company["ticker"]
                            if ticker not in prices_map:
                                field_name = f"market_data.prices.{ticker}"
                                add_missing(
                                    field_name,
                                    f"No historical price series was supplied for {ticker}.",
                                    details={"ticker": ticker},
                                )
                                performance_missing.append(field_name)
                    performance_modules: list[dict[str, Any]] = []
                    if analysis_flags.get("historical_performance"):
                        performance_modules.append({
                            "module": "historical_performance",
                            "missing_inputs": list(performance_missing),
                        })
                    if analysis_flags.get("risk"):
                        performance_modules.append({
                            "module": "risk_analysis",
                            "missing_inputs": list(performance_missing),
                        })
                    if performance_modules:
                        steps.append({
                            "step_id": f"S{len(steps) + 1}",
                            "capability": "analyze_historical_performance",
                            "depends_on": [],
                            "modules": performance_modules,
                        })

        # -------------------------------------------------------------- normalized plan
        normalized_plan: dict[str, Any] = {
            "request_id": request_id,
            "task_type": task_type,
            "companies": normalized_companies,
            "market_data": market_resolved,
            "analysis": analysis_flags,
            "period": period,
            "comparison_currency": comparison_currency,
            "risk_free_rate": risk_free_rate,
            "options": options,
            "output": output,
            "licensing": licensing_records,
        }
        if task_type == "financial_calculation":
            normalized_plan["calculation"] = calculation
            normalized_plan["inputs"] = calculation_inputs
            normalized_plan["rate_unit"] = rate_unit

        valid = not errors
        return self._compiled(
            errors, warnings, missing_inputs, input_issues, steps,
            request_id, task_type, analysis_flags,
            normalized_plan if valid else None,
        )

    def validate(self, plan: Any, *, base_dir: str | pathlib.Path | None = None) -> dict[str, Any]:
        """Validate a plan and return a summary suitable for callers and scripts."""
        compiled = self.compile(plan, base_dir=base_dir)
        return {
            "valid": compiled["valid"],
            "task_type": compiled["task_type"],
            "request_id": compiled["request_id"],
            "errors": compiled["errors"],
            "warnings": compiled["warnings"],
            "missing_inputs": compiled["missing_inputs"],
            "input_issues": compiled["input_issues"],
            "analysis": compiled["analysis_flags"],
            "steps": compiled["steps"],
            "normalized_plan": compiled["plan"],
        }

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _compiled(
        errors: list[dict[str, Any]],
        warnings: list[str],
        missing_inputs: list[str],
        input_issues: list[dict[str, Any]],
        steps: list[dict[str, Any]],
        request_id: str | None,
        task_type: str | None,
        analysis_flags: dict[str, bool],
        plan: dict[str, Any] | None,
    ) -> dict[str, Any]:
        return {
            "valid": not errors,
            "errors": errors,
            "warnings": warnings,
            "missing_inputs": missing_inputs,
            "input_issues": input_issues,
            "steps": steps,
            "request_id": request_id,
            "task_type": task_type,
            "analysis_flags": analysis_flags,
            "plan": plan,
            "skill_version": SKILL_VERSION,
        }
