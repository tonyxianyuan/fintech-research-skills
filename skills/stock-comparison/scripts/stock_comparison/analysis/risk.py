"""Risk comparison: beta and pairwise correlation on aligned trading dates.

Returns are computed between consecutive common observation dates so that
different market calendars (for example US and Hong Kong holidays) never
require forward-filling prices. Returns are local-currency simple returns;
FX translation is not applied and is recorded as a limitation.
"""
from __future__ import annotations

import math
from typing import Any

from ..adapters.calculator_adapter import CalculatorAdapter
from ..models import COMPUTED, DISPLAY_NUMBER, SKIPPED, make_entry
from ..registry import RISK_ORDER, describe_metric
from .comparison import build_comparison_row
from .performance import aligned_returns, pearson_correlation

_BETA_FORMULA = "beta = Cov(R_asset, R_benchmark) / Var(R_benchmark), sample statistics on aligned simple returns"


def _catalog(metric: str) -> dict[str, Any]:
    spec = describe_metric(metric)
    return {"display": spec["display"], "unit": spec["unit"]}


def _benchmark_sources(benchmark: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not benchmark:
        return []
    meta = benchmark.get("metadata") or {}
    return [{
        "type": "benchmark",
        "ticker": benchmark.get("ticker") or meta.get("ticker"),
        "file_name": meta.get("file_name"),
        "source": meta.get("source"),
        "currency": meta.get("currency"),
    }]


def _price_sources(performance: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Return the price-series sources recorded on a performance bundle."""
    if not performance:
        return []
    for metric in ("cumulative_return", "annualized_return"):
        entry = (performance.get("historical_metrics") or {}).get(metric)
        if entry and entry.get("sources"):
            return [dict(item) for item in entry["sources"]]
    return []


def _currency_pair_note(
    label_a: str,
    currency_a: str | None,
    label_b: str,
    currency_b: str | None,
    effect: str,
) -> str | None:
    if currency_a and currency_b and currency_a != currency_b:
        return (
            f"Trading currency of {label_a} ({currency_a}) differs from {label_b} ({currency_b}); "
            f"{effect} uses local-currency returns and includes currency movement without FX translation."
        )
    if not currency_a or not currency_b:
        unknown = [
            label for label, currency in ((label_a, currency_a), (label_b, currency_b)) if not currency
        ]
        return (
            f"Trading currency is unknown for {', '.join(unknown)}; currency effects on {effect} cannot be verified."
        )
    return None


def _beta_skip(
    reason: str,
    benchmark: dict[str, Any] | None,
    extra: dict[str, Any] | None = None,
    *,
    price_sources: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    spec = _catalog("beta")
    return make_entry(
        SKIPPED,
        reason=reason,
        display=spec["display"],
        formula=_BETA_FORMULA,
        sources=[*(price_sources or []), *_benchmark_sources(benchmark)],
        extra={"unit": spec["unit"], **(extra or {})},
    )


def compute_beta(
    ticker: str,
    series: list[Any],
    benchmark: dict[str, Any] | None,
    calculator: CalculatorAdapter,
    *,
    company_currency: str | None = None,
    price_sources: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Compute one company's beta against its supplied benchmark price series."""
    if benchmark is None:
        return _beta_skip(
            f"No benchmark price history was supplied for {ticker}; beta is not computed.",
            None,
            price_sources=price_sources,
        )
    benchmark_label = benchmark.get("ticker") or "benchmark"
    if benchmark.get("status") != "ok":
        return _beta_skip(
            f"Benchmark price history '{benchmark_label}' is unavailable: {benchmark.get('reason')}",
            benchmark,
            price_sources=price_sources,
        )
    if not series:
        return _beta_skip(
            f"Company price history is unavailable for {ticker}; beta is not computed.",
            benchmark,
            price_sources=price_sources,
        )
    aligned = aligned_returns(series, benchmark.get("series") or [])
    benchmark_meta = benchmark.get("metadata") or {}
    benchmark_currency = benchmark_meta.get("currency")
    currency_note = _currency_pair_note(
        ticker, company_currency, f"benchmark '{benchmark_label}'", benchmark_currency, "beta",
    )
    benchmark_extra = {
        "benchmark_ticker": benchmark_label,
        "benchmark_source": benchmark_meta.get("source"),
        "company_currency": company_currency,
        "benchmark_currency": benchmark_currency,
        "window": aligned["info"],
    }
    if aligned["status"] != COMPUTED:
        return _beta_skip(aligned["reason"], benchmark, extra=benchmark_extra, price_sources=price_sources)
    envelope, error = calculator.safe_calculate(
        "beta",
        {"asset_returns": aligned["returns_a"], "market_returns": aligned["returns_b"]},
    )
    if error is not None:
        return _beta_skip(error, benchmark, extra=benchmark_extra, price_sources=price_sources)
    value = envelope["result"]["beta"]
    spec = _catalog("beta")
    assumptions = [
        "Beta is estimated from simple returns computed between consecutive common observation dates "
        "(US and Hong Kong trading calendars are not assumed to match).",
        "Returns are local-currency returns; currency translation is not applied.",
        "Beta depends on the benchmark choice and observation window and is not a forecast.",
        *list(envelope.get("assumptions") or []),
    ]
    if currency_note:
        assumptions.insert(2, currency_note)
    return make_entry(
        COMPUTED,
        value=value,
        display=spec["display"],
        formula=envelope.get("formula") or _BETA_FORMULA,
        inputs={
            "asset_returns": aligned["returns_a"],
            "market_returns": aligned["returns_b"],
            "observations": len(aligned["returns_a"]),
        },
        input_fields=["asset_returns", "market_returns"],
        periods_used=[],
        calculator="beta",
        method="calculator",
        sources=[*(price_sources or []), *_benchmark_sources(benchmark)],
        assumptions=assumptions,
        extra={
            "unit": spec["unit"],
            "method": "calculator",
            **benchmark_extra,
        },
    )


def _correlation_entry(
    ticker_a: str,
    ticker_b: str,
    series_a: list[Any],
    series_b: list[Any],
    *,
    currency_a: str | None = None,
    currency_b: str | None = None,
    sources: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    assumptions = [
        "Returns are computed between consecutive common observation dates; no prices are forward-filled.",
        "Returns are local-currency simple returns; cross-currency co-movement is not translated.",
        "Correlation measures linear co-movement, not causation or tail dependence.",
    ]
    currency_note = _currency_pair_note(ticker_a, currency_a, ticker_b, currency_b, "correlation")
    if currency_note:
        assumptions.insert(2, currency_note)
    base = {
        "pair": [ticker_a, ticker_b],
        "display": DISPLAY_NUMBER,
        "formula": "Pearson correlation = Cov(R_a, R_b) / (sd_a x sd_b) of simple returns on common dates",
        "assumptions": assumptions,
        "sources": [*(sources or [])],
        "currencies": {ticker_a: currency_a, ticker_b: currency_b},
    }
    if not series_a or not series_b:
        missing = [ticker for ticker, series in ((ticker_a, series_a), (ticker_b, series_b)) if not series]
        return {
            **base,
            "status": SKIPPED,
            "value": None,
            "reason": f"Historical price series is unavailable for: {', '.join(missing)}.",
            "observations": {"price_observations": 0, "return_observations": 0},
            "window": {"start_date": None, "end_date": None},
        }
    aligned = aligned_returns(series_a, series_b)
    info = aligned["info"]
    if aligned["status"] != COMPUTED:
        return {
            **base,
            "status": SKIPPED,
            "value": None,
            "reason": aligned["reason"],
            "observations": {"price_observations": info["price_observations"], "return_observations": info["return_observations"]},
            "window": {"start_date": info["start_date"], "end_date": info["end_date"]},
        }
    correlation = pearson_correlation(aligned["returns_a"], aligned["returns_b"])
    if correlation is None:
        return {
            **base,
            "status": SKIPPED,
            "value": None,
            "reason": "Correlation is undefined because at least one aligned return series has zero variance.",
            "observations": {"price_observations": info["price_observations"], "return_observations": info["return_observations"]},
            "window": {"start_date": info["start_date"], "end_date": info["end_date"]},
        }
    correlation = max(-1.0, min(1.0, correlation))
    return {
        **base,
        "status": COMPUTED,
        "value": correlation,
        "reason": None,
        "observations": {"price_observations": info["price_observations"], "return_observations": info["return_observations"]},
        "window": {"start_date": info["start_date"], "end_date": info["end_date"]},
    }


def analyze_risk(
    companies: list[str],
    performance_by_company: dict[str, dict[str, Any]],
    series_by_ticker: dict[str, list[Any]],
    benchmarks_by_company: dict[str, dict[str, Any]],
    *,
    calculator: CalculatorAdapter,
) -> dict[str, Any]:
    """Return per-company risk metrics, risk comparison rows and correlations."""
    currencies = {
        ticker: (performance_by_company.get(ticker) or {}).get("currency")
        for ticker in companies
    }
    price_sources_by_ticker = {
        ticker: _price_sources(performance_by_company.get(ticker))
        for ticker in companies
    }
    risk_metrics: dict[str, dict[str, Any]] = {}
    for ticker in companies:
        performance = performance_by_company.get(ticker) or {}
        metrics = dict(performance.get("risk_metrics") or {})
        for metric in ("annualized_volatility", "max_drawdown", "sharpe_ratio"):
            if metric not in metrics:
                spec = _catalog(metric)
                metrics[metric] = make_entry(
                    SKIPPED,
                    reason="Historical price analysis was not run for this company.",
                    display=spec["display"],
                    extra={"unit": spec["unit"]},
                )
        metrics["beta"] = compute_beta(
            ticker,
            series_by_ticker.get(ticker) or [],
            benchmarks_by_company.get(ticker),
            calculator,
            company_currency=currencies.get(ticker),
            price_sources=price_sources_by_ticker.get(ticker),
        )
        risk_metrics[ticker] = {metric: metrics[metric] for metric in RISK_ORDER}

    correlations: list[dict[str, Any]] = []
    for index, ticker_a in enumerate(companies):
        for ticker_b in companies[index + 1:]:
            correlations.append(_correlation_entry(
                ticker_a, ticker_b,
                series_by_ticker.get(ticker_a) or [],
                series_by_ticker.get(ticker_b) or [],
                currency_a=currencies.get(ticker_a),
                currency_b=currencies.get(ticker_b),
                sources=[
                    *price_sources_by_ticker.get(ticker_a, []),
                    *price_sources_by_ticker.get(ticker_b, []),
                ],
            ))

    relevant_companies = [
        ticker for ticker in companies
        if (performance_by_company.get(ticker) or {}).get("status") == COMPUTED
    ]
    risk_caveats: list[str] = []
    known_currencies = {currencies[ticker] for ticker in relevant_companies if currencies.get(ticker)}
    if len(known_currencies) > 1:
        detail = ", ".join(f"{ticker}={currencies.get(ticker) or 'unknown'}" for ticker in relevant_companies)
        risk_caveats.append(
            f"Trading currencies differ ({detail}); risk statistics use local-currency price returns "
            "and do not translate currency effects."
        )
    unknown_currency = [ticker for ticker in relevant_companies if not currencies.get(ticker)]
    if unknown_currency:
        risk_caveats.append(
            f"Trading currency is unknown for {', '.join(unknown_currency)}; cross-currency comparability "
            "of risk statistics cannot be verified."
        )

    rows: dict[str, dict[str, Any]] = {}
    for metric in RISK_ORDER:
        entries = {ticker: risk_metrics[ticker][metric] for ticker in companies}
        rows[metric] = build_comparison_row(
            metric,
            entries,
            companies=companies,
            accounting_relevant=False,
            extra_caveats=risk_caveats or None,
        )
    return {
        "risk_metrics": risk_metrics,
        "risk_comparisons": {"metrics": rows, "correlations": correlations},
    }
