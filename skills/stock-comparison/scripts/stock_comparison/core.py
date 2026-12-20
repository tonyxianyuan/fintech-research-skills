"""StockComparator: orchestration for offline stock comparison.

The comparator loads user-supplied local financial statements, market
snapshots, historical price series, benchmarks and FX records, validates them,
delegates financial analysis to the Financial Statement Analyzer and
calculations to the Financial Calculator, and returns a structured JSON-
compatible result that ``analysis.report_builder`` can render as Markdown.
"""
from __future__ import annotations

import datetime as _dt
import math
from typing import Any

from .adapters import CalculatorAdapter, FinancialAdapter
from .analysis.comparison import collect_missing_metric_data, comparison_summary, detect_key_differences
from .analysis.fundamentals import compare_fundamentals, extract_fundamentals
from .analysis.performance import analyze_price_series, compare_historical, skipped_performance
from .analysis.risk import analyze_risk
from .analysis.valuation import compare_valuation, compute_valuation, invalid_snapshot_valuation
from .data_loader import load_price_rows, load_snapshots
from .models import (
    COMPUTED,
    INCOMPLETE,
    INVALID_INPUT,
    LICENSING_FIELDS,
    NOT_COMPARABLE,
    SCHEMA_VERSION,
    SKILL_NAME,
    SKILL_VERSION,
    SKIPPED,
    InputValidationError,
    StockComparisonError,
    issue,
)
from .normalization.currency import normalize_currency, normalize_fx_rates
from .normalization.periods import align_period
from .normalization.ticker import normalize_companies, normalize_ticker
from .registry import (
    FUNDAMENTAL_CATEGORIES,
    HISTORICAL_ORDER,
    RISK_ORDER,
    VALUATION_ORDER,
    get_capabilities,
)
from .validator import summarize_issues, validate_snapshot

_LICENSING_NOTICE = (
    "Licensing metadata is recorded as supplied by the user. Unknown values remain unknown; the Skill "
    "does not determine, infer or grant redistribution rights. Users are responsible for ensuring they "
    "have the appropriate rights to process and share their supplied datasets, and source datasets are "
    "not redistributed with generated reports."
)

_ALLOWED_MARKET_KEYS = ("snapshots", "prices", "fx_rates", "benchmarks", "risk_free_rate", "licensing")
_ALLOWED_OPTION_KEYS = ("use_adjusted_close", "annualization_periods")

_BASE_LIMITATIONS = [
    "The Skill operates offline on user-supplied data; it does not fetch, verify against or reconcile with live market data, filings APIs or third-party datasets.",
    "No accounting standard conversion is performed; US GAAP, IFRS/HKFRS and CAS measurements may differ and are flagged as caveats.",
    "Comparisons are computed only across aligned reporting periods and compatible accounting bases; otherwise metrics are marked not_comparable or incomplete with explicit reasons.",
    "Financial statement extraction, normalization, validation and ratio computation are delegated to the Financial Statement Analyzer; its limitations also apply.",
    "Market snapshots are point-in-time user inputs; market capitalization and valuation multiples are not adjusted for subsequent corporate actions or share-count changes.",
    "Historical price analysis requires a continuous price series in a single trading currency; missing trading days are not filled and mixed currencies are rejected.",
    "Volatility, correlation and beta are historical sample statistics and do not predict future risk or returns.",
    "Forward-looking valuation metrics require explicit user-supplied forecasts; the Skill never generates earnings forecasts.",
    "Lease liabilities, short-term investments, non-controlling interests and diluted share counts are not adjusted in enterprise value or per-share multiples.",
    "Key differences use deterministic materiality screens and neutral prompts; they are factual observations, not investment advice or recommendations.",
]


class StockComparator:
    """Reusable offline comparison engine for two or more listed companies."""

    def __init__(
        self,
        *,
        balance_basis: str = "average",
        use_adjusted_close: bool = False,
        annualization_periods: int = 252,
        financial_adapter: FinancialAdapter | None = None,
        calculator: CalculatorAdapter | None = None,
    ) -> None:
        if balance_basis not in ("average", "ending"):
            raise InputValidationError(
                f"balance_basis must be 'average' or 'ending', got '{balance_basis}'.",
                code="invalid_argument",
            )
        self.balance_basis = balance_basis
        self.use_adjusted_close = bool(use_adjusted_close)
        self.annualization_periods = self._validate_annualization(annualization_periods)
        self.financial_adapter = financial_adapter or FinancialAdapter(balance_basis=balance_basis)
        self.calculator = calculator or CalculatorAdapter()

    # ------------------------------------------------------------------ public
    def compare(
        self,
        companies: Any,
        financial_data: dict[str, Any] | None = None,
        market_data: dict[str, Any] | None = None,
        *,
        mode: str = "auto",
        period: str | None = None,
        comparison_currency: str | None = None,
        risk_free_rate: float | None = None,
        options: dict[str, Any] | None = None,
        include_valuation: bool | None = None,
    ) -> dict[str, Any]:
        """Compare two or more companies using user-supplied local data.

        ``companies`` is a list of ticker strings (or objects with ``ticker``
        and optional ``market``/``name``). ``financial_data`` maps tickers to
        local statement files, normalized Financial Statement Analyzer
        payloads or completed analyzer results. ``market_data`` supports
        ``snapshots``, ``prices``, ``benchmarks``, ``fx_rates``,
        ``risk_free_rate`` and ``licensing``.

        ``include_valuation`` defaults to True for fundamentals mode. A caller
        that requests only financial-statement analysis may pass False so
        valuation is recorded as not_requested without snapshot warnings or
        missing-data records.
        """
        if include_valuation is not None and not isinstance(include_valuation, bool):
            raise InputValidationError(
                "include_valuation must be a boolean when supplied.",
                code="invalid_include_valuation",
            )
        company_specs = normalize_companies(companies)
        tickers = [spec["ticker"] for spec in company_specs]
        ticker_specs = {spec["ticker"]: spec for spec in company_specs}
        resolved_options = self._resolve_options(options)
        market = self._validate_market_data(market_data)
        if financial_data is not None and not isinstance(financial_data, dict):
            raise InputValidationError(
                "financial_data must be a mapping of ticker to a local statement file, normalized payload or analyzer result.",
                code="invalid_financial_data",
            )

        warnings: list[str] = []
        issues: list[dict[str, Any]] = []
        missing_data: list[dict[str, Any]] = []
        limitations: list[str] = list(_BASE_LIMITATIONS)

        def add_warning(message: str) -> None:
            if message and message not in warnings:
                warnings.append(message)

        def record_issue(ticker: str | None, item: dict[str, Any]) -> None:
            normalized = dict(item)
            if ticker and not normalized.get("ticker"):
                normalized["ticker"] = ticker
            issues.append(normalized)
            if normalized.get("severity") in ("error", "warning"):
                prefix = f"[{normalized.get('ticker') or 'comparison'}] "
                add_warning(prefix + str(normalized.get("message")))

        for spec in company_specs:
            for note in spec["notes"]:
                add_warning(f"{spec['ticker']}: {note}")

        resolved_mode = self._resolve_mode(mode, financial_data, market, add_warning)
        run_fundamentals = resolved_mode in ("fundamentals", "fundamentals_and_historical_performance")
        run_performance = resolved_mode in ("historical_performance", "fundamentals_and_historical_performance")
        run_valuation = run_fundamentals and (include_valuation is not False)

        comparison_currency_norm = normalize_currency(comparison_currency) if comparison_currency else None
        fx_rates = normalize_fx_rates(market.get("fx_rates"))
        risk_free = self._resolve_risk_free_rate(risk_free_rate, market.get("risk_free_rate"))
        if period is not None and not isinstance(period, str):
            raise InputValidationError("period must be a string such as 'FY2025'.", code="invalid_period")

        # -------------------------------------------------------- financial data
        analyses: dict[str, dict[str, Any] | None] = {ticker: None for ticker in tickers}
        financial_sources: dict[str, dict[str, Any]] = {
            ticker: {"status": "not_requested"} for ticker in tickers
        }
        if run_fundamentals:
            financial_by_ticker = self._map_company_sources(
                financial_data, company_specs, label="financial_data", add_warning=add_warning,
            )
            for ticker in tickers:
                source = financial_by_ticker.get(ticker)
                if source is None:
                    financial_sources[ticker] = {"status": "unavailable", "reason": "No financial statement data was supplied."}
                    missing_data.append({
                        "ticker": ticker, "scope": "financial_statements", "field": None,
                        "period": period, "reason": "No financial statement data was supplied for this company.",
                    })
                    add_warning(f"No financial statement data was supplied for {ticker}.")
                    continue
                loaded = self.financial_adapter.load(
                    ticker,
                    source,
                    company_name=ticker_specs[ticker].get("name"),
                    listing_market=ticker_specs[ticker]["market"],
                )
                analysis = loaded["analysis"]
                analyses[ticker] = analysis
                financial_sources[ticker] = loaded["source"]
                for upstream_warning in analysis.get("warnings") or []:
                    add_warning(f"[{ticker}] {upstream_warning}")
                for upstream_limit in analysis.get("limitations") or []:
                    limitations.append(f"[{ticker}] {upstream_limit}")
                for non_comparable in (analysis.get("company") or {}).get("non_comparable_metrics") or []:
                    limitations.append(f"[{ticker}] Non-comparable metric note: {non_comparable}")
                validation_summary = (analysis.get("validation") or {}).get("summary") or {}
                if validation_summary.get("fail"):
                    add_warning(
                        f"[{ticker}] Financial Statement Analyzer validation reported "
                        f"{validation_summary.get('fail')} failed check(s); inspect validation details."
                    )
                for check in (analysis.get("validation") or {}).get("checks") or []:
                    if check.get("status") == "fail":
                        record_issue(ticker, issue(
                            "financial_validation_fail",
                            f"Financial Statement Analyzer check '{check.get('check')}' failed for "
                            f"{check.get('period') or 'period unavailable'}: {check.get('message')}",
                            severity="error",
                            scope="financial_statement",
                            ticker=ticker,
                            field=check.get("check"),
                            details={
                                "statement": check.get("statement"),
                                "period": check.get("period"),
                                "difference": check.get("difference"),
                                "tolerance": check.get("tolerance"),
                            },
                        ))

        # -------------------------------------------------------- period alignment
        if run_fundamentals:
            company_periods = {
                ticker: ((analyses.get(ticker) or {}).get("periods") or [])
                for ticker in tickers
            }
            alignment = align_period(company_periods, period)
            periods_aligned = alignment["status"] == "aligned"
            if alignment.get("note"):
                add_warning(alignment["note"])
                limitations.append(alignment["note"])
            if not periods_aligned and any(company_periods.values()):
                add_warning(f"Reporting periods are not aligned: {alignment['reason']}")
                limitations.append(f"Reporting periods are not aligned: {alignment['reason']}")
        else:
            alignment = {
                "status": "not_applicable",
                "period": None,
                "reason": "Historical performance mode does not use financial reporting periods.",
                "companies": {ticker: None for ticker in tickers},
                "missing_companies": [],
                "fiscal_year_end_aligned": None,
                "note": None,
            }
            periods_aligned = False
            if period is not None:
                add_warning("The 'period' option was ignored because mode='historical_performance'.")

        company_periods_selected: dict[str, dict[str, Any] | None] = {}
        for ticker in tickers:
            analysis = analyses.get(ticker)
            selected: dict[str, Any] | None = None
            if analysis:
                periods = analysis.get("periods") or []
                aligned_period = alignment.get("period")
                if periods_aligned and aligned_period:
                    selected = next((item for item in periods if item.get("id") == aligned_period), None)
                if selected is None and periods:
                    selected = periods[0]
            company_periods_selected[ticker] = selected

        accounting_standards: dict[str, str | None] = {}
        for ticker in tickers:
            company_info = ((analyses.get(ticker) or {}).get("company") or {})
            standard = company_info.get("accounting_standard")
            accounting_standards[ticker] = standard if standard else ("unknown" if analyses.get(ticker) else None)

        # Upstream missing data for the period that is actually analyzed
        if run_fundamentals:
            for ticker in tickers:
                analysis = analyses.get(ticker)
                selected = company_periods_selected.get(ticker)
                if not analysis or not selected:
                    continue
                pid = selected.get("id")
                for item in analysis.get("missing_data") or []:
                    if item.get("period") not in (None, pid):
                        continue
                    missing_data.append({
                        "ticker": ticker,
                        "scope": "financial_statement",
                        "statement": item.get("statement"),
                        "field": item.get("field"),
                        "period": item.get("period"),
                        "reason": item.get("reason"),
                        "upstream": "financial_statement_analyzer",
                    })

        # -------------------------------------------------------- fundamentals
        financial_metrics: dict[str, dict[str, Any]] = {}
        fundamental_comparisons: dict[str, dict[str, Any]] = {}
        if run_fundamentals:
            metrics_by_company: dict[str, dict[str, Any]] = {}
            for ticker in tickers:
                analysis = analyses.get(ticker)
                selected = company_periods_selected.get(ticker)
                pid = selected.get("id") if selected else None
                metrics = extract_fundamentals(analysis, pid, ticker=ticker)
                metrics_by_company[ticker] = metrics
                company_info = (analysis or {}).get("company") or {}
                financial_metrics[ticker] = {
                    "ticker": ticker,
                    "status": COMPUTED if analysis is not None else SKIPPED,
                    "reason": None if analysis is not None else "No financial statement data was supplied.",
                    "period": pid,
                    "period_metadata": selected,
                    "accounting_standard": company_info.get("accounting_standard") or ("unknown" if analysis is not None else None),
                    "reporting_currency": company_info.get("reporting_currency"),
                    "reporting_unit": company_info.get("reporting_unit"),
                    "reporting_currency_name": company_info.get("reporting_currency_name"),
                    "accounting_standard_evidence": company_info.get("accounting_standard_evidence"),
                    "standard_presentation_notes": company_info.get("standard_presentation_notes"),
                    "non_comparable_metrics": company_info.get("non_comparable_metrics"),
                    "validation_summary": (analysis.get("validation") or {}).get("summary") if analysis else None,
                    "source": financial_sources.get(ticker),
                    "metrics": metrics,
                }
            periods_by_company = {
                ticker: (company_periods_selected.get(ticker) or {}).get("id")
                for ticker in tickers
            }
            fundamental_comparisons = compare_fundamentals(
                metrics_by_company,
                companies=tickers,
                accounting_standards=accounting_standards,
                periods_by_company=periods_by_company,
                periods_aligned=periods_aligned,
                period_reason=alignment.get("reason"),
                comparison_currency=comparison_currency_norm,
                fx_rates=fx_rates,
                fiscal_year_end_note=alignment.get("note"),
            )
            for category_rows in fundamental_comparisons.values():
                for row in category_rows.values():
                    for conversion_ticker, conversion in row.get("conversions", {}).items():
                        if conversion:
                            conversion.setdefault("ticker", conversion_ticker)

        # -------------------------------------------------------- market snapshots
        validated_snapshots: dict[str, dict[str, Any]] = {}
        snapshot_sources: dict[str, dict[str, Any]] = {
            ticker: {"status": "not_requested"} for ticker in tickers
        }
        if run_valuation:
            raw_snapshots = self._map_snapshots(market.get("snapshots"), company_specs, add_warning)
            snapshot_fx_records: list[dict[str, Any]] = []
            for ticker in tickers:
                raw_snapshot = raw_snapshots.get(ticker)
                if raw_snapshot is None:
                    snapshot_sources[ticker] = {"status": "unavailable", "reason": "No market snapshot was supplied."}
                    continue
                validation = validate_snapshot(raw_snapshot, ticker_specs[ticker])
                validated_snapshots[ticker] = validation
                for item in validation["issues"]:
                    record_issue(ticker, item)
                    if item.get("code") in (
                        "missing_shares_outstanding", "missing_snapshot_field", "missing_source",
                        "incomplete_snapshot_fx_rate", "invalid_shares_outstanding",
                    ):
                        missing_data.append({
                            "ticker": ticker,
                            "scope": "market_snapshot",
                            "field": item.get("field"),
                            "period": validation["snapshot"].get("observation_date"),
                            "reason": item.get("message"),
                            "upstream": "stock_comparison.validator",
                        })
                clean = validation["snapshot"]
                snapshot_sources[ticker] = {
                    "status": "provided" if validation["valid"] else "invalid_input",
                    "source": clean.get("source"),
                    "observation_date": clean.get("observation_date"),
                    "data_timestamp": clean.get("data_timestamp"),
                    "trading_currency": clean.get("currency"),
                    "share_class": clean.get("share_class"),
                }
                if validation["valid"] and clean.get("snapshot_fx"):
                    snapshot_fx_records.append(clean["snapshot_fx"])
            if snapshot_fx_records:
                fx_rates = normalize_fx_rates([*fx_rates, *snapshot_fx_records])
            for ticker in tickers:
                if ticker not in validated_snapshots:
                    missing_data.append({
                        "ticker": ticker, "scope": "market_snapshot", "field": None, "period": None,
                        "reason": "No market snapshot was supplied for this company; valuation metrics are skipped.",
                    })
                    add_warning(f"No market snapshot was supplied for {ticker}; valuation comparison is skipped.")

        # -------------------------------------------------------- valuation
        valuation_metrics: dict[str, dict[str, Any]] = {}
        valuation_comparisons: dict[str, dict[str, Any]] = {}
        if run_valuation:
            for ticker in tickers:
                validation = validated_snapshots.get(ticker)
                analysis = analyses.get(ticker)
                selected = company_periods_selected.get(ticker)
                pid = selected.get("id") if selected else None
                if validation is None:
                    valuation_metrics[ticker] = compute_valuation(
                        ticker, analysis, None, pid, fx_rates, self.calculator,
                    )
                    continue
                if not validation["valid"]:
                    error_messages = [
                        item["message"] for item in validation["issues"] if item.get("severity") == "error"
                    ] or ["Market snapshot validation failed."]
                    reason = "Market snapshot is invalid: " + "; ".join(error_messages)
                    valuation_metrics[ticker] = invalid_snapshot_valuation(
                        ticker, reason, validation["snapshot"],
                    )
                    continue
                bundle = compute_valuation(
                    ticker, analysis, validation["snapshot"], pid, fx_rates, self.calculator,
                )
                valuation_metrics[ticker] = bundle
                for item in bundle.get("issues") or []:
                    record_issue(ticker, item)
            observations = {
                ticker: (valuation_metrics.get(ticker) or {}).get("observation_date") for ticker in tickers
            }
            valuation_comparisons = compare_valuation(
                valuation_metrics,
                companies=tickers,
                accounting_standards=accounting_standards,
                periods_by_company={
                    ticker: (company_periods_selected.get(ticker) or {}).get("id") for ticker in tickers
                },
                periods_aligned=periods_aligned,
                period_reason=alignment.get("reason"),
                comparison_currency=comparison_currency_norm,
                fx_rates=fx_rates,
                observation_dates=observations,
            )

        # -------------------------------------------------------- price history
        performance_by_company: dict[str, dict[str, Any]] = {}
        price_metadata: dict[str, dict[str, Any]] = {
            ticker: {"status": "not_requested"} for ticker in tickers
        }
        benchmarks_loaded: dict[str, dict[str, Any]] = {}
        if run_performance:
            price_cfg = market.get("prices")
            if not isinstance(price_cfg, dict) or not price_cfg:
                raise InputValidationError(
                    "market_data['prices'] must be a mapping of ticker to price rows, JSON or a local CSV/XLSX/JSON path.",
                    code="invalid_price_data",
                )
            prices_by_ticker = self._map_company_sources(
                price_cfg, company_specs, label="market_data['prices']", add_warning=add_warning,
            )
            for ticker in tickers:
                source = prices_by_ticker.get(ticker)
                if source is None:
                    reason = f"No historical price data was supplied for {ticker}."
                    performance_by_company[ticker] = skipped_performance(ticker, reason)
                    price_metadata[ticker] = {"status": "unavailable", "reason": reason}
                    missing_data.append({
                        "ticker": ticker, "scope": "price_history", "field": None, "period": None,
                        "reason": reason,
                    })
                    add_warning(reason)
                    continue
                snapshot_currency = (
                    ((validated_snapshots.get(ticker) or {}).get("snapshot") or {}).get("currency")
                )
                loaded = load_price_rows(source, ticker=ticker, default_currency=snapshot_currency)
                metadata = loaded["metadata"]
                price_metadata[ticker] = metadata
                for item in loaded["issues"]:
                    record_issue(ticker, item)
                    if item.get("code") in ("missing_price_skipped", "missing_adjusted_close", "missing_currency"):
                        missing_data.append({
                            "ticker": ticker,
                            "scope": "price_history",
                            "field": item.get("field"),
                            "period": None,
                            "reason": item.get("message"),
                            "upstream": "stock_comparison.data_loader",
                        })
                if metadata.get("status") == "invalid_input":
                    error_messages = [
                        item["message"] for item in loaded["issues"] if item.get("severity") == "error"
                    ]
                    reason = "Price series is invalid: " + ("; ".join(error_messages) or "validation failed")
                    performance_by_company[ticker] = skipped_performance(ticker, reason, metadata, status="invalid_input")
                    continue
                performance = analyze_price_series(
                    loaded["rows"],
                    metadata,
                    ticker=ticker,
                    use_adjusted_close=resolved_options["use_adjusted_close"],
                    annualization_periods=resolved_options["annualization_periods"],
                    risk_free_rate=risk_free,
                    calculator=self.calculator,
                )
                performance_by_company[ticker] = performance
                if performance["status"] != COMPUTED:
                    add_warning(f"{ticker}: {performance['reason']}")

            benchmarks_cfg = market.get("benchmarks")
            if benchmarks_cfg is not None:
                if not isinstance(benchmarks_cfg, dict):
                    raise InputValidationError(
                        "market_data['benchmarks'] must be a mapping of company ticker to benchmark price rows or a local path.",
                        code="invalid_benchmark_data",
                    )
                benchmark_sources = self._map_company_sources(
                    benchmarks_cfg, company_specs, label="market_data['benchmarks']", add_warning=add_warning,
                )
                for ticker in tickers:
                    benchmark_source = benchmark_sources.get(ticker)
                    if benchmark_source is None:
                        continue
                    loaded = load_price_rows(benchmark_source, ticker=None, default_currency=None)
                    metadata = loaded["metadata"]
                    for item in loaded["issues"]:
                        item = dict(item)
                        if item.get("severity") in ("error", "warning"):
                            add_warning(f"[benchmark for {ticker}] {item.get('message')}")
                    benchmark_label = metadata.get("ticker") or "BENCHMARK"
                    if metadata.get("status") == "invalid_input":
                        error_messages = [
                            item["message"] for item in loaded["issues"] if item.get("severity") == "error"
                        ]
                        reason = "Benchmark price series is invalid: " + ("; ".join(error_messages) or "validation failed")
                        benchmarks_loaded[ticker] = {
                            "status": "invalid_input", "reason": reason, "ticker": benchmark_label,
                            "series": [], "metadata": metadata,
                        }
                        add_warning(f"{ticker}: {reason}")
                        continue
                    benchmark_performance = analyze_price_series(
                        loaded["rows"], metadata, ticker=benchmark_label,
                        use_adjusted_close=False,
                        annualization_periods=resolved_options["annualization_periods"],
                        risk_free_rate=None, calculator=self.calculator,
                    )
                    if benchmark_performance["status"] == COMPUTED:
                        benchmarks_loaded[ticker] = {
                            "status": "ok", "reason": None, "ticker": benchmark_label,
                            "series": benchmark_performance["_internal"]["series"], "metadata": metadata,
                        }
                    else:
                        benchmarks_loaded[ticker] = {
                            "status": benchmark_performance["status"],
                            "reason": benchmark_performance["reason"],
                            "ticker": benchmark_label, "series": [], "metadata": metadata,
                        }
                        add_warning(f"[benchmark for {ticker}] {benchmark_performance['reason']}")

        # -------------------------------------------------------- historical + risk
        historical_performance_metrics: dict[str, dict[str, Any]] = {}
        historical_comparisons: dict[str, Any] = {"metrics": {}, "relative_performance": []}
        risk_metrics: dict[str, dict[str, Any]] = {}
        risk_comparisons: dict[str, Any] = {"metrics": {}, "correlations": []}
        if run_performance:
            series_by_ticker: dict[str, list[Any]] = {}
            for ticker in tickers:
                performance = performance_by_company[ticker]
                internal = performance.pop("_internal", {"series": [], "returns": []})
                series_by_ticker[ticker] = internal.get("series") or []
                historical_performance_metrics[ticker] = {
                    "ticker": ticker,
                    "status": performance.get("status"),
                    "reason": performance.get("reason"),
                    "price_basis": performance.get("price_basis"),
                    "currency": performance.get("currency"),
                    "window": performance.get("window"),
                    "metrics": performance.get("historical_metrics") or {},
                }
            historical_comparisons = compare_historical(
                performance_by_company,
                series_by_ticker,
                companies=tickers,
                currencies={
                    ticker: (performance_by_company[ticker].get("currency")) for ticker in tickers
                },
            )
            risk_result = analyze_risk(
                tickers,
                performance_by_company,
                series_by_ticker,
                benchmarks_loaded,
                calculator=self.calculator,
            )
            risk_metrics = risk_result["risk_metrics"]
            risk_comparisons = risk_result["risk_comparisons"]

        # -------------------------------------------------------- key differences
        all_rows: list[dict[str, Any]] = []
        if run_fundamentals:
            for category, metric_names in FUNDAMENTAL_CATEGORIES:
                for metric in metric_names:
                    all_rows.append(fundamental_comparisons[category][metric])
        if run_valuation:
            for metric in VALUATION_ORDER:
                all_rows.append(valuation_comparisons[metric])
        if run_performance:
            for metric in HISTORICAL_ORDER:
                all_rows.append(historical_comparisons["metrics"][metric])
            for metric in RISK_ORDER:
                all_rows.append(risk_comparisons["metrics"][metric])
        key_differences = detect_key_differences(all_rows, limit=12)

        comparison_results = {
            "key_differences": key_differences,
            "summary": {
                "fundamentals": comparison_summary([
                    fundamental_comparisons[category][metric]
                    for category, metric_names in FUNDAMENTAL_CATEGORIES for metric in metric_names
                ]) if run_fundamentals else None,
                "valuation": comparison_summary([
                    valuation_comparisons[metric] for metric in VALUATION_ORDER
                ]) if run_valuation else None,
                "historical_performance": comparison_summary([
                    historical_comparisons["metrics"][metric] for metric in HISTORICAL_ORDER
                ]) if run_performance else None,
                "risk": comparison_summary([
                    risk_comparisons["metrics"][metric] for metric in RISK_ORDER
                ]) if run_performance else None,
            },
        }

        # -------------------------------------------------------- missing data from metrics
        if run_fundamentals:
            for record in collect_missing_metric_data(
                financial_metrics, ticker_order=tickers, scope="fundamental_metric",
                period=(alignment.get("period")),
            ):
                if record.get("status") in (INCOMPLETE, INVALID_INPUT) or "FX rate" in str(record.get("reason")):
                    missing_data.append(record)
        if run_valuation:
            for ticker in tickers:
                bundle_metrics = (valuation_metrics.get(ticker) or {}).get("metrics") or {}
                for metric, entry in bundle_metrics.items():
                    if entry.get("status") == INCOMPLETE or "FX rate" in str(entry.get("reason")):
                        missing_data.append({
                            "ticker": ticker, "scope": "valuation_metric", "field": metric,
                            "period": (valuation_metrics.get(ticker) or {}).get("period"),
                            "reason": entry.get("reason"), "status": entry.get("status"),
                        })
        if run_performance:
            for ticker in tickers:
                bundle = historical_performance_metrics[ticker]
                for scope, metrics_key, entries in (
                    ("historical_metric", "metrics", bundle.get("metrics") or {}),
                    ("risk_metric", "metrics", (risk_metrics.get(ticker) or {})),
                ):
                    for metric, entry in entries.items():
                        if entry.get("status") == INCOMPLETE or (entry.get("status") == SKIPPED and entry.get("reason")):
                            missing_data.append({
                                "ticker": ticker, "scope": scope, "field": metric, "period": None,
                                "reason": entry.get("reason"), "status": entry.get("status"),
                            })

        # -------------------------------------------------------- company overview
        companies_out: list[dict[str, Any]] = []
        for spec in company_specs:
            ticker = spec["ticker"]
            analysis = analyses.get(ticker)
            company_info = (analysis or {}).get("company") or {}
            validation = validated_snapshots.get(ticker)
            clean_snapshot = (validation or {}).get("snapshot") or {}
            performance = historical_performance_metrics.get(ticker) or {}
            benchmark = benchmarks_loaded.get(ticker)
            price_meta = price_metadata.get(ticker) or {}
            companies_out.append({
                "ticker": ticker,
                "original_ticker": spec["original_ticker"],
                "name": company_info.get("name") or spec.get("name") or clean_snapshot.get("company_name"),
                "market": spec["market"],
                "listing_market": company_info.get("listing_market"),
                "share_class": clean_snapshot.get("share_class") or "unspecified",
                "accounting_standard": accounting_standards.get(ticker) or "unknown",
                "reporting_currency": company_info.get("reporting_currency"),
                "reporting_currency_name": company_info.get("reporting_currency_name"),
                "reporting_unit": company_info.get("reporting_unit"),
                "fiscal_year_end": company_info.get("fiscal_year_end"),
                "periods": [item.get("id") for item in ((analysis or {}).get("periods") or [])],
                "data_available": {
                    "financial_statements": analysis is not None,
                    "market_snapshot": bool(validation and validation.get("valid")),
                    "price_history": performance.get("status") == COMPUTED,
                    "benchmark": bool(benchmark and benchmark.get("status") == "ok"),
                    "price_source": price_meta.get("source") if performance else None,
                },
            })

        # -------------------------------------------------------- data sources, licensing
        licensings: list[dict[str, Any]] = []
        for ticker in tickers:
            if run_fundamentals:
                licensings.append(self._licensing_record(
                    "financial_statements", ticker, None, financial_sources.get(ticker),
                ))
            if run_valuation:
                validation = validated_snapshots.get(ticker)
                if validation is not None:
                    licensings.append(self._licensing_record(
                        "market_snapshot", ticker, validation["snapshot"].get("licensing"),
                        snapshot_sources.get(ticker),
                    ))
            if run_performance:
                meta = price_metadata.get(ticker) or {}
                if meta.get("status") not in (None, "not_requested", "unavailable"):
                    licensings.append(self._licensing_record("price_history", ticker, meta.get("licensing"), meta))
                benchmark = benchmarks_loaded.get(ticker)
                if benchmark:
                    licensings.append(self._licensing_record(
                        "benchmark", ticker, (benchmark.get("metadata") or {}).get("licensing"),
                        benchmark.get("metadata"),
                    ))
        user_licensing = market.get("licensing")
        if user_licensing is not None:
            if isinstance(user_licensing, dict):
                entries = [user_licensing]
            elif isinstance(user_licensing, list):
                entries = user_licensing
            else:
                raise InputValidationError(
                    "market_data['licensing'] must be an object or a list of licensing objects.",
                    code="invalid_licensing",
                )
            for entry in entries:
                if not isinstance(entry, dict):
                    raise InputValidationError(
                        "Each licensing entry must be an object.", code="invalid_licensing",
                    )
                record = {
                    "scope": entry.get("scope") or "user_supplied",
                    "ticker": entry.get("ticker"),
                    "status": "provided" if any(entry.get(field) is not None for field in LICENSING_FIELDS) else "unknown",
                }
                for field in LICENSING_FIELDS:
                    record[field] = entry.get(field)
                record["licensing_source"] = "user_supplied"
                licensings.append(record)

        data_sources = {
            "financial_statements": {
                ticker: financial_sources.get(ticker, {"status": "not_requested"}) for ticker in tickers
            },
            "market_snapshots": {
                ticker: snapshot_sources.get(ticker, {"status": "not_requested"}) for ticker in tickers
            },
            "price_history": {
                ticker: (
                    {
                        "status": meta.get("status"),
                        "ticker": meta.get("ticker"),
                        "file_name": meta.get("file_name"),
                        "file_format": meta.get("file_format"),
                        "source": meta.get("source"),
                        "currency": meta.get("currency"),
                        "adjustment_method": meta.get("adjustment_method"),
                        "data_timestamp": meta.get("data_timestamp"),
                        "row_count": meta.get("row_count"),
                        "observation_count": meta.get("observation_count"),
                    }
                    if meta.get("status") not in (None, "not_requested") else {"status": "not_requested"}
                )
                for ticker, meta in price_metadata.items()
            },
            "benchmarks": self._benchmark_sources(tickers, benchmarks_loaded, run_performance),
            "fx_rates": [dict(record) for record in fx_rates],
        }

        calculation_assumptions = [
            "All calculations are deterministic Python; no LLM is invoked and no network request is made.",
            "Ratios are stored as decimal fractions (0.10 = 10%) and displayed as percentages unless shown as a multiple, number or currency amount.",
            "FX conversion uses only user-supplied rates where 1 source_currency = rate target_currency; rate date, rate source and direction are recorded.",
            "Market capitalization = snapshot share price x snapshot shares outstanding.",
            "Trailing P/E uses reported basic EPS of the aligned annual period only (interim or partial periods are skipped; TTM earnings are not constructed); forward P/E uses only an explicitly supplied forward EPS forecast.",
            "Valuation multiples with flow denominators (trailing P/E, earnings yield, P/S, EV/EBITDA) are computed only for annual reporting periods; interim amounts are not annualized and TTM figures are not constructed.",
            "Enterprise value = market capitalization (reporting currency) + total debt - cash and cash equivalents; incomplete debt or cash yields an explicit incomplete status.",
            "EV/EBITDA uses EBITDA = reported operating income + positive depreciation and amortization magnitude from the same annual reporting period and reporting currency as enterprise value; negative D&A is rejected.",
            "Historical returns use close prices by default (price return; dividends excluded); adjusted close is used only when explicitly requested.",
            "Cumulative return = last price / first price - 1; annualized return = (1 + cumulative return) ** (365.25 / calendar days) - 1.",
            f"Annualized volatility = sample standard deviation of periodic simple returns x sqrt({resolved_options['annualization_periods']}); the default 252 is a user-selectable convention, not a shared trading-calendar assumption.",
            "Correlation and beta align price series on common observation dates and use local-currency simple returns; missing trading days are not filled.",
            "Historical return comparisons and relative performance use local-currency price returns; cross-currency comparisons are not translated into a common currency, exclude FX effects and carry explicit currency caveats.",
            "Sharpe ratio = (annualized return - risk-free rate) / annualized volatility using the Financial Calculator; skipped when the risk-free rate is absent or volatility is zero.",
            "Material key differences use deterministic absolute/relative screens with neutral interpretation prompts; they are not investment recommendations.",
        ]
        if resolved_options["use_adjusted_close"]:
            calculation_assumptions.append(
                "Adjusted close prices were explicitly requested for historical returns; the documented adjustment method is recorded when supplied."
            )
        else:
            calculation_assumptions.append("Close prices are used for historical returns; dividends are excluded and adjusted close is not substituted.")
        if not run_fundamentals:
            calculation_assumptions.append(
                "Fundamental, valuation and accounting comparisons were not run because mode='historical_performance'."
            )
        if resolved_mode == "fundamentals":
            calculation_assumptions.append(
                "Historical price performance and risk analysis were not run because financial fundamentals were requested."
            )
        if run_fundamentals and not run_valuation:
            calculation_assumptions.append(
                "Valuation analysis was not requested; no market snapshots were evaluated and no valuation warnings or missing-data records were generated."
            )

        result: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "skill": {"name": SKILL_NAME, "version": SKILL_VERSION},
            "status": "ok",
            "generated_at": _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "mode": resolved_mode,
            "analysis_scope": {
                "fundamentals": run_fundamentals,
                "valuation": run_valuation,
                "historical_performance": run_performance,
                "risk": run_performance,
            },
            "options": {
                "balance_basis": self.balance_basis,
                "use_adjusted_close": resolved_options["use_adjusted_close"],
                "annualization_periods": resolved_options["annualization_periods"],
                "comparison_currency": comparison_currency_norm,
                "risk_free_rate": risk_free,
                "requested_period": period,
            },
            "companies": companies_out,
            "markets": {ticker: ticker_specs[ticker]["market"] for ticker in tickers},
            "reporting_periods": {
                "status": alignment.get("status"),
                "period": alignment.get("period"),
                "reason": alignment.get("reason"),
                "fiscal_year_end_aligned": alignment.get("fiscal_year_end_aligned"),
                "note": alignment.get("note"),
                "companies": alignment.get("companies") or {ticker: None for ticker in tickers},
                "selected_period_by_company": {
                    ticker: (company_periods_selected.get(ticker) or {}).get("id") for ticker in tickers
                },
            },
            "data_sources": data_sources,
            "financial_metrics": financial_metrics,
            "financial_comparisons": fundamental_comparisons,
            "valuation_metrics": valuation_metrics,
            "valuation_comparisons": valuation_comparisons,
            "historical_performance_metrics": historical_performance_metrics,
            "historical_comparisons": historical_comparisons,
            "risk_metrics": risk_metrics,
            "risk_comparisons": risk_comparisons,
            "comparison_results": comparison_results,
            "warnings": warnings,
            "missing_data": missing_data,
            "validation": {
                "issues": issues,
                "summary": summarize_issues(issues),
            },
            "limitations": limitations,
            "calculation_assumptions": calculation_assumptions,
            "licensing": {
                "notice": _LICENSING_NOTICE,
                "metadata": licensings,
            },
            "capabilities": get_capabilities(),
        }
        return result

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _validate_annualization(value: Any) -> int:
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise InputValidationError(
                "annualization_periods must be a positive integer (default 252).",
                code="invalid_options",
                details={"annualization_periods": value},
            )
        return value

    def _resolve_options(self, options: dict[str, Any] | None) -> dict[str, Any]:
        resolved = {
            "use_adjusted_close": self.use_adjusted_close,
            "annualization_periods": self.annualization_periods,
        }
        if options is None:
            return resolved
        if not isinstance(options, dict):
            raise InputValidationError("options must be an object.", code="invalid_options")
        unknown = sorted(set(options) - set(_ALLOWED_OPTION_KEYS))
        if unknown:
            raise InputValidationError(
                f"Unknown option(s): {', '.join(unknown)}.",
                code="invalid_options",
                hint=f"Allowed options: {', '.join(_ALLOWED_OPTION_KEYS)}.",
            )
        if "use_adjusted_close" in options:
            if not isinstance(options["use_adjusted_close"], bool):
                raise InputValidationError("options.use_adjusted_close must be a boolean.", code="invalid_options")
            resolved["use_adjusted_close"] = options["use_adjusted_close"]
        if "annualization_periods" in options:
            resolved["annualization_periods"] = self._validate_annualization(options["annualization_periods"])
        return resolved

    @staticmethod
    def _validate_market_data(market_data: Any) -> dict[str, Any]:
        if market_data is None:
            return {}
        if not isinstance(market_data, dict):
            raise InputValidationError("market_data must be an object or None.", code="invalid_market_data")
        unknown = sorted(set(market_data) - set(_ALLOWED_MARKET_KEYS))
        if unknown:
            raise InputValidationError(
                f"Unknown market_data key(s): {', '.join(unknown)}.",
                code="invalid_market_data",
                hint=f"Allowed keys: {', '.join(_ALLOWED_MARKET_KEYS)}.",
            )
        return market_data

    @staticmethod
    def _resolve_mode(mode: Any, financial_data: Any, market: dict[str, Any], add_warning) -> str:
        if mode is None:
            mode = "auto"
        if not isinstance(mode, str):
            raise InputValidationError("mode must be 'auto', 'fundamentals' or 'historical_performance'.", code="invalid_mode")
        normalized = mode.strip().lower()
        if normalized == "performance":
            normalized = "historical_performance"
        if normalized not in ("auto", "fundamentals", "historical_performance"):
            raise InputValidationError(
                f"Unsupported mode '{mode}'. Supported modes: auto, fundamentals, historical_performance.",
                code="invalid_mode",
            )
        has_financial = isinstance(financial_data, dict) and bool(financial_data)
        has_prices = bool(market.get("prices"))
        if normalized == "auto":
            if has_financial and has_prices:
                return "fundamentals_and_historical_performance"
            if has_financial:
                return "fundamentals"
            if has_prices:
                return "historical_performance"
            raise InputValidationError(
                "mode='auto' requires either financial_data or market_data['prices'].",
                code="missing_input_data",
            )
        if normalized == "fundamentals":
            if not has_financial:
                raise InputValidationError(
                    "mode='fundamentals' requires financial_data.",
                    code="missing_financial_data",
                )
            if has_prices:
                add_warning("mode='fundamentals' selected: price history was supplied but historical performance analysis was not run.")
            return "fundamentals"
        if not has_prices:
            raise InputValidationError(
                "mode='historical_performance' requires market_data['prices'].",
                code="missing_price_data",
            )
        if has_financial:
            add_warning("mode='historical_performance' selected: financial_data was supplied but fundamental and valuation analysis was not run.")
        if market.get("snapshots") is not None:
            add_warning("mode='historical_performance' selected: market snapshots were ignored.")
        return "historical_performance"

    @staticmethod
    def _resolve_risk_free_rate(explicit: Any, from_market: Any) -> float | None:
        value = explicit if explicit is not None else from_market
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise InputValidationError(
                "risk_free_rate must be an annual decimal number (for example 0.04 for 4%).",
                code="invalid_risk_free_rate",
            )
        number = float(value)
        if not math.isfinite(number) or number <= -1.0:
            raise InputValidationError(
                "risk_free_rate must be a finite decimal strictly greater than -1 (for example 0.04 for 4%).",
                code="invalid_risk_free_rate",
                details={"risk_free_rate": value},
            )
        return number

    @staticmethod
    def _match_company_key(raw_key: Any, company_specs: list[dict[str, Any]]) -> str | None:
        tickers = [spec["ticker"] for spec in company_specs]
        if isinstance(raw_key, str):
            key_text = raw_key.strip()
            for spec in company_specs:
                if key_text == spec["ticker"] or key_text == spec.get("original_ticker"):
                    return spec["ticker"]
            try:
                normalized = normalize_ticker(key_text)["normalized"]
            except InputValidationError:
                return None
            if normalized in tickers:
                return normalized
        return None

    def _map_company_sources(
        self,
        mapping: Any,
        company_specs: list[dict[str, Any]],
        *,
        label: str,
        add_warning,
    ) -> dict[str, Any]:
        if mapping is None:
            return {}
        if not isinstance(mapping, dict):
            raise InputValidationError(
                f"{label} must be a mapping of ticker to local source.",
                code="invalid_data_mapping",
            )
        mapped: dict[str, Any] = {}
        for raw_key, source in mapping.items():
            ticker = self._match_company_key(raw_key, company_specs)
            if ticker is None:
                add_warning(f"Ignored {label} entry '{raw_key}': it does not match a requested company.")
                continue
            if ticker in mapped:
                raise InputValidationError(
                    f"Duplicate {label} entries for '{ticker}'.",
                    code="duplicate_company_data",
                    details={"ticker": ticker},
                )
            mapped[ticker] = source
        return mapped

    def _map_snapshots(
        self,
        raw_source: Any,
        company_specs: list[dict[str, Any]],
        add_warning,
    ) -> dict[str, dict[str, Any]]:
        if raw_source is None:
            return {}
        loaded = load_snapshots(raw_source)
        result: dict[str, dict[str, Any]] = {}
        tickers = [spec["ticker"] for spec in company_specs]
        for raw in loaded:
            raw_ticker = raw.get("ticker_raw")
            if not raw_ticker:
                raise InputValidationError(
                    "Every market snapshot requires a ticker.",
                    code="invalid_snapshot_ticker",
                )
            try:
                normalized = normalize_ticker(raw_ticker, raw.get("market"))["normalized"]
            except InputValidationError as exc:
                raise InputValidationError(
                    f"Market snapshot ticker '{raw_ticker}' is invalid: {exc.message}",
                    code="invalid_snapshot_ticker",
                    details={"ticker": raw_ticker},
                ) from exc
            if normalized not in tickers:
                add_warning(f"Ignored market snapshot for '{normalized}': it is not a requested company.")
                continue
            if normalized in result:
                raise InputValidationError(
                    f"Duplicate market snapshots supplied for '{normalized}'; provide exactly one snapshot per company.",
                    code="duplicate_snapshot",
                    details={"ticker": normalized},
                )
            result[normalized] = raw
        return result

    @staticmethod
    def _licensing_record(
        scope: str,
        ticker: str,
        provided: dict[str, Any] | None,
        source_meta: dict[str, Any] | None,
    ) -> dict[str, Any]:
        values = provided or {}
        record: dict[str, Any] = {
            "scope": scope,
            "ticker": ticker,
            "status": "provided" if any(values.get(field) is not None for field in LICENSING_FIELDS) else "unknown",
        }
        for field in LICENSING_FIELDS:
            record[field] = values.get(field)
        record["licensing_source"] = "user_supplied" if values else "not_provided"
        if source_meta:
            record["source"] = source_meta.get("source") or source_meta.get("type")
            record["file_name"] = source_meta.get("file_name")
        return record

    @staticmethod
    def _benchmark_sources(
        tickers: list[str],
        benchmarks_loaded: dict[str, dict[str, Any]],
        run_performance: bool,
    ) -> dict[str, dict[str, Any]]:
        sources: dict[str, dict[str, Any]] = {}
        for ticker in tickers:
            benchmark = benchmarks_loaded.get(ticker)
            if benchmark is None:
                sources[ticker] = {"status": "not_requested" if not run_performance else "unavailable"}
                continue
            metadata = benchmark.get("metadata") or {}
            sources[ticker] = {
                "status": benchmark.get("status"),
                "ticker": benchmark.get("ticker"),
                "file_name": metadata.get("file_name"),
                "source": metadata.get("source"),
                "currency": metadata.get("currency"),
            }
        return sources


def compare(
    companies: Any,
    financial_data: dict[str, Any] | None = None,
    market_data: dict[str, Any] | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """Module-level shortcut for ``StockComparator().compare(...)``."""
    return StockComparator().compare(companies, financial_data=financial_data, market_data=market_data, **kwargs)
