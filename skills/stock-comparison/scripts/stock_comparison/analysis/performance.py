"""Historical price performance from user-supplied price series.

Conventions
-----------
- Close prices are used by default (price return; dividends are excluded).
  ``adjusted_close`` is used only when the caller explicitly sets
  ``use_adjusted_close=True`` and records the documented adjustment method.
- Rows without a usable price are omitted with an explicit warning; prices are
  never interpolated or forward-filled. Duplicate dates, non-positive prices
  and mixed currencies are rejected as ``invalid_input``.
- Simple returns: ``P_t / P_{t-1} - 1`` between consecutive valid
  observations. Log returns: ``ln(P_t / P_{t-1})``.
- Cumulative return: ``P_last / P_first - 1``.
- Annualized return: ``(1 + cumulative_return) ** (365.25 / calendar_days) - 1``
  using the elapsed calendar days between the first and last observation.
- Annualized volatility: sample standard deviation (n - 1) of periodic simple
  returns multiplied by ``sqrt(annualization_periods)`` (default 252). This is
  a user-selectable convention and is not a claim about one universal trading
  calendar.
- Maximum drawdown: maximum over the window of ``1 - P_t / running_peak``,
  reported as a positive fraction (0.25 means a 25% decline).
- Sharpe ratio: ``(annualized_return - risk_free_rate) / annualized_volatility``
  through the Financial Calculator; skipped when the risk-free rate is not
  supplied or volatility is zero.
"""
from __future__ import annotations

import datetime as _dt
import math
from typing import Any

from ..adapters.calculator_adapter import CalculatorAdapter
from ..models import (
    COMPUTED,
    DISPLAY_NUMBER,
    DISPLAY_PERCENT,
    SKIPPED,
    make_entry,
)
from ..normalization.periods import parse_date
from ..registry import HISTORICAL_ORDER, describe_metric
from .comparison import build_comparison_row

_HISTORICAL_ASSUMPTIONS = [
    "Price returns exclude dividends unless an adjusted close series is explicitly selected.",
    "No interpolation or forward-filling is applied to missing trading days.",
]


def _catalog(metric: str) -> dict[str, Any]:
    spec = describe_metric(metric)
    return {"display": spec["display"], "unit": spec["unit"]}


def _price_sources(meta: dict[str, Any]) -> list[dict[str, Any]]:
    return [{
        "type": "price_history",
        "file_name": meta.get("file_name"),
        "format": meta.get("file_format"),
        "source": meta.get("source"),
        "currency": meta.get("currency"),
    }]


def _skip(metric: str, reason: str, *, meta: dict[str, Any] | None = None, formula: str | None = None, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    spec = _catalog(metric)
    return make_entry(
        SKIPPED,
        reason=reason,
        display=spec["display"],
        formula=formula,
        sources=_price_sources(meta or {}),
        extra={"unit": spec["unit"], **(extra or {})},
    )


def _series_from_rows(rows: list[dict[str, Any]], price_field: str) -> tuple[list[tuple[_dt.date, float]], int]:
    series: list[tuple[_dt.date, float]] = []
    missing = 0
    for row in rows:
        value = row.get(price_field)
        if value is None:
            missing += 1
            continue
        series.append((parse_date(row["date"]), float(value)))
    series.sort(key=lambda item: item[0])
    return series, missing


def _sample_stdev(values: list[float]) -> float:
    n = len(values)
    mean = sum(values) / n
    return math.sqrt(sum((value - mean) ** 2 for value in values) / (n - 1))


def _max_drawdown(series: list[tuple[_dt.date, float]]) -> dict[str, Any]:
    peak_value = series[0][1]
    peak_date = series[0][0]
    max_drawdown = 0.0
    max_peak_date = peak_date
    max_trough_date = peak_date
    for date, price in series:
        if price > peak_value:
            peak_value = price
            peak_date = date
        drawdown = 1.0 - price / peak_value
        if drawdown > max_drawdown:
            max_drawdown = drawdown
            max_peak_date = peak_date
            max_trough_date = date
    return {
        "value": max_drawdown,
        "peak_date": max_peak_date.isoformat(),
        "trough_date": max_trough_date.isoformat(),
    }


def analyze_price_series(
    rows: list[dict[str, Any]],
    metadata: dict[str, Any],
    *,
    ticker: str,
    use_adjusted_close: bool = False,
    annualization_periods: int = 252,
    risk_free_rate: float | None = None,
    calculator: CalculatorAdapter,
) -> dict[str, Any]:
    """Compute historical performance and risk metrics for one price series."""
    price_field = "adjusted_close" if use_adjusted_close else "close"
    price_basis = "adjusted_close" if use_adjusted_close else "close"
    sources = _price_sources(metadata)
    currency = metadata.get("currency")
    base_extra = {"price_basis": price_basis, "currency": currency}
    currency_note = (
        f"Returns and risk statistics use prices in the series trading currency ({currency}); no FX translation is applied."
        if currency
        else "Trading currency is not identified for this price series; returns and risk statistics are local-currency and no FX translation is applied."
    )

    series, missing_count = _series_from_rows(rows, price_field)
    if len(series) < 2:
        reason = (
            f"At least two valid {'adjusted close' if use_adjusted_close else 'close'} observations are required; "
            f"found {len(series)}."
        )
        if missing_count:
            reason += f" {missing_count} row(s) had no usable {price_basis} value."
        historical = {metric: _skip(metric, reason, meta=metadata) for metric in HISTORICAL_ORDER}
        risk = {metric: _skip(metric, reason, meta=metadata) for metric in ("annualized_volatility", "max_drawdown", "sharpe_ratio")}
        return {
            "status": SKIPPED,
            "reason": reason,
            "ticker": ticker,
            "price_basis": price_basis,
            "currency": currency,
            "window": None,
            "historical_metrics": historical,
            "risk_metrics": risk,
            "_internal": {"series": [], "returns": []},
        }

    first_date, first_price = series[0]
    last_date, last_price = series[-1]
    calendar_days = (last_date - first_date).days
    observations = len(series)
    returns: list[dict[str, Any]] = []
    simple_returns: list[float] = []
    log_returns: list[float] = []
    for index in range(1, len(series)):
        prev_date, prev_price = series[index - 1]
        date, price = series[index]
        simple = price / prev_price - 1.0
        log_return = math.log(price / prev_price)
        simple_returns.append(simple)
        log_returns.append(log_return)
        returns.append({"date": date.isoformat(), "simple": simple, "log": log_return})

    window = {
        "start_date": first_date.isoformat(),
        "end_date": last_date.isoformat(),
        "calendar_days": calendar_days,
        "observations": observations,
        "return_observations": len(simple_returns),
        "skipped_missing_rows": missing_count,
        "annualization_periods": annualization_periods,
    }
    price_basis_note = (
        f"Adjusted close prices were explicitly selected"
        + (f" (documented adjustment method: {metadata.get('adjustment_method')})." if metadata.get("adjustment_method") else "; adjustment method was not documented in the dataset.")
        if use_adjusted_close
        else "Close prices are used (price return; dividends are excluded)."
    )

    cumulative = last_price / first_price - 1.0
    historical: dict[str, dict[str, Any]] = {}
    historical["cumulative_return"] = make_entry(
        COMPUTED,
        value=cumulative,
        display=DISPLAY_PERCENT,
        formula="Cumulative return = Last price / First price - 1",
        inputs={"first_price": first_price, "last_price": last_price},
        periods_used=[],
        method="direct",
        sources=sources,
        assumptions=[price_basis_note, currency_note, *_HISTORICAL_ASSUMPTIONS],
        extra={
            "unit": "ratio",
            **base_extra,
            "window": window,
            "first_date": first_date.isoformat(),
            "last_date": last_date.isoformat(),
        },
    )

    if calendar_days <= 0:
        historical["annualized_return"] = _skip(
            "annualized_return",
            "The observation window spans zero calendar days; annualized return is undefined.",
            meta=metadata,
            formula="Annualized return = (1 + cumulative return) ^ (365.25 / calendar days) - 1",
            extra={"window": window},
        )
    else:
        annualized = (1.0 + cumulative) ** (365.25 / calendar_days) - 1.0
        historical["annualized_return"] = make_entry(
            COMPUTED,
            value=annualized,
            display=DISPLAY_PERCENT,
            formula="Annualized return = (1 + cumulative return) ^ (365.25 / calendar days) - 1",
            inputs={"cumulative_return": cumulative, "calendar_days": calendar_days},
            periods_used=[],
            method="direct",
            sources=sources,
            assumptions=[price_basis_note, currency_note, *_HISTORICAL_ASSUMPTIONS],
            extra={"unit": "ratio", **base_extra, "window": window},
        )

    risk: dict[str, dict[str, Any]] = {}
    if len(simple_returns) < 2:
        volatility_reason = "At least three price observations (two returns) are required for volatility."
        risk["annualized_volatility"] = _skip(
            "annualized_volatility", volatility_reason, meta=metadata,
            formula="Annualized volatility = Sample standard deviation of simple returns x sqrt(annualization_periods)",
            extra={"window": window},
        )
        volatility_value: float | None = None
    else:
        periodic_volatility = _sample_stdev(simple_returns)
        volatility_value = periodic_volatility * math.sqrt(annualization_periods)
        risk["annualized_volatility"] = make_entry(
            COMPUTED,
            value=volatility_value,
            display=DISPLAY_PERCENT,
            formula="Annualized volatility = Sample standard deviation of simple returns x sqrt(annualization_periods)",
            inputs={
                "return_observations": len(simple_returns),
                "annualization_periods": annualization_periods,
                "periodic_volatility": periodic_volatility,
            },
            periods_used=[],
            method="direct",
            sources=sources,
            assumptions=[
                price_basis_note,
                currency_note,
                "Volatility uses sample standard deviation (n - 1) of periodic simple returns; "
                "annualization_periods is a user-selectable convention (default 252).",
                *_HISTORICAL_ASSUMPTIONS,
            ],
            extra={"unit": "ratio", **base_extra, "window": window},
        )

    drawdown = _max_drawdown(series)
    risk["max_drawdown"] = make_entry(
        COMPUTED,
        value=drawdown["value"],
        display=DISPLAY_PERCENT,
        formula="Maximum drawdown = max over t of (1 - Price_t / Running peak price)",
        inputs={"peak_price_date": drawdown["peak_date"], "trough_price_date": drawdown["trough_date"]},
        periods_used=[],
        method="direct",
        sources=sources,
        assumptions=[price_basis_note, currency_note, *_HISTORICAL_ASSUMPTIONS],
        extra={
            "unit": "ratio",
            **base_extra,
            "window": window,
            "peak_date": drawdown["peak_date"],
            "trough_date": drawdown["trough_date"],
            "note": "Maximum drawdown is reported as a positive fraction of the peak price.",
        },
    )

    sharpe_formula = "Sharpe ratio = (Annualized return - Risk-free rate) / Annualized volatility"
    annualized_entry = historical["annualized_return"]
    if risk_free_rate is None:
        risk["sharpe_ratio"] = _skip(
            "sharpe_ratio", "Risk-free rate was not supplied; Sharpe ratio is not computed.",
            meta=metadata, formula=sharpe_formula, extra={"window": window},
        )
    elif annualized_entry["status"] != COMPUTED or volatility_value is None:
        reason = "Annualized return and annualized volatility are required for the Sharpe ratio."
        if "annualized_return" in historical and historical["annualized_return"]["status"] != COMPUTED:
            reason = historical["annualized_return"].get("reason") or reason
        elif "annualized_volatility" in risk and risk["annualized_volatility"]["status"] != COMPUTED:
            reason = risk["annualized_volatility"].get("reason") or reason
        risk["sharpe_ratio"] = _skip("sharpe_ratio", reason, meta=metadata, formula=sharpe_formula, extra={"window": window})
    else:
        envelope, error = calculator.safe_calculate(
            "sharpe_ratio",
            {
                "expected_return": annualized_entry["value"],
                "risk_free_rate": risk_free_rate,
                "volatility": volatility_value,
            },
        )
        if error is not None:
            risk["sharpe_ratio"] = _skip("sharpe_ratio", error, meta=metadata, formula=sharpe_formula, extra={"window": window})
        else:
            value = envelope["result"]["sharpe_ratio"]
            risk["sharpe_ratio"] = make_entry(
                COMPUTED,
                value=value,
                display=DISPLAY_NUMBER,
                formula=envelope.get("formula") or sharpe_formula,
                inputs={
                    "expected_return": annualized_entry["value"],
                    "risk_free_rate": risk_free_rate,
                    "volatility": volatility_value,
                },
                input_fields=["expected_return", "risk_free_rate", "volatility"],
                periods_used=[],
                calculator="sharpe_ratio",
                method="calculator",
                sources=sources,
                assumptions=[
                    "Sharpe ratio uses the geometric annualized return and annualized volatility from this window.",
                    currency_note,
                    "The risk-free rate is an annual decimal supplied by the user; no rate is retrieved; it is not currency-converted.",
                    *list(envelope.get("assumptions") or []),
                ],
                extra={"unit": "number", **base_extra, "window": window},
            )

    return {
        "status": COMPUTED,
        "reason": None,
        "ticker": ticker,
        "price_basis": price_basis,
        "currency": currency,
        "window": window,
        "historical_metrics": {metric: historical[metric] for metric in HISTORICAL_ORDER},
        "risk_metrics": risk,
        "_internal": {
            "series": [(date.isoformat(), price) for date, price in series],
            "returns": returns,
        },
    }


def skipped_performance(ticker: str, reason: str, metadata: dict[str, Any] | None = None, *, status: str = SKIPPED) -> dict[str, Any]:
    """Return a performance bundle with every metric skipped or invalid."""
    meta = metadata or {}
    historical = {metric: _skip(metric, reason, meta=meta, extra={"status": status}) for metric in HISTORICAL_ORDER}
    risk = {metric: _skip(metric, reason, meta=meta, extra={"status": status}) for metric in ("annualized_volatility", "max_drawdown", "sharpe_ratio")}
    if status == "invalid_input":
        for entry in (*historical.values(), *risk.values()):
            entry["status"] = "invalid_input"
    return {
        "status": status,
        "reason": reason,
        "ticker": ticker,
        "price_basis": None,
        "currency": meta.get("currency"),
        "window": None,
        "historical_metrics": historical,
        "risk_metrics": risk,
        "_internal": {"series": [], "returns": []},
    }


def _iso_series(series: list[Any]) -> list[tuple[_dt.date, float]]:
    result = []
    for item in series:
        if isinstance(item, (tuple, list)) and len(item) == 2:
            result.append((parse_date(item[0], "date"), float(item[1])))
    result.sort(key=lambda pair: pair[0])
    return result


def aligned_returns(series_a: list[Any], series_b: list[Any]) -> dict[str, Any]:
    """Align two price series on common dates and compute simple returns."""
    a = _iso_series(series_a)
    b = _iso_series(series_b)
    map_a = {date: price for date, price in a}
    map_b = {date: price for date, price in b}
    common_dates = sorted(set(map_a) & set(map_b))
    info = {
        "price_observations": len(common_dates),
        "return_observations": max(0, len(common_dates) - 1),
        "start_date": common_dates[0].isoformat() if common_dates else None,
        "end_date": common_dates[-1].isoformat() if common_dates else None,
    }
    if len(common_dates) < 3:
        return {
            "status": SKIPPED,
            "reason": f"At least three common observation dates (two returns) are required; found {len(common_dates)}.",
            "returns_a": [],
            "returns_b": [],
            "info": info,
        }
    returns_a: list[float] = []
    returns_b: list[float] = []
    for index in range(1, len(common_dates)):
        prev_date = common_dates[index - 1]
        date = common_dates[index]
        returns_a.append(map_a[date] / map_a[prev_date] - 1.0)
        returns_b.append(map_b[date] / map_b[prev_date] - 1.0)
    return {
        "status": COMPUTED,
        "reason": None,
        "returns_a": returns_a,
        "returns_b": returns_b,
        "info": info,
    }


def pearson_correlation(returns_a: list[float], returns_b: list[float]) -> float | None:
    n = len(returns_a)
    if n < 2 or len(returns_b) != n:
        return None
    mean_a = sum(returns_a) / n
    mean_b = sum(returns_b) / n
    covariance = sum((a - mean_a) * (b - mean_b) for a, b in zip(returns_a, returns_b))
    variance_a = sum((a - mean_a) ** 2 for a in returns_a)
    variance_b = sum((b - mean_b) ** 2 for b in returns_b)
    if variance_a <= 0.0 or variance_b <= 0.0:
        return None
    return covariance / math.sqrt(variance_a * variance_b)


def _summarize_relative(base_series: list[Any], company_series: list[Any]) -> dict[str, Any]:
    a = _iso_series(base_series)
    b = _iso_series(company_series)
    map_a = {date: price for date, price in a}
    map_b = {date: price for date, price in b}
    common = sorted(set(map_a) & set(map_b))
    if len(common) < 2:
        return {
            "status": SKIPPED,
            "reason": f"At least two common observation dates are required for relative performance; found {len(common)}.",
            "common_start": common[0].isoformat() if common else None,
            "common_end": common[-1].isoformat() if common else None,
            "common_observations": len(common),
        }
    base_return = map_a[common[-1]] / map_a[common[0]] - 1.0
    company_return = map_b[common[-1]] / map_b[common[0]] - 1.0
    days = (common[-1] - common[0]).days
    return {
        "status": COMPUTED,
        "reason": None,
        "common_start": common[0].isoformat(),
        "common_end": common[-1].isoformat(),
        "common_calendar_days": days,
        "common_observations": len(common),
        "base_cumulative_return": base_return,
        "company_cumulative_return": company_return,
        "relative_difference": company_return - base_return,
        "formula": "Relative difference = Company cumulative return - Base cumulative return over common dates",
    }


def compare_historical(
    historical_by_company: dict[str, dict[str, Any]],
    series_by_ticker: dict[str, list[Any]],
    *,
    companies: list[str],
    currencies: dict[str, str | None],
) -> dict[str, Any]:
    """Build historical metric comparison rows and relative performance."""
    currency_values = {ticker: currencies.get(ticker) for ticker in companies}
    known_currencies = {ticker: value for ticker, value in currency_values.items() if value}
    currency_caveats = [
        "Historical comparisons use local-currency price returns and are not translated into a common currency; "
        "cross-currency comparisons exclude FX effects."
    ]
    if len(set(known_currencies.values())) > 1:
        detail = ", ".join(f"{ticker}={currency_values.get(ticker) or 'unknown'}" for ticker in companies)
        currency_caveats.append(
            f"Trading currencies differ ({detail}); return comparisons are in local currencies and exclude FX translation."
        )
    unknown_currency = [ticker for ticker, value in currency_values.items() if not value]
    if unknown_currency:
        currency_caveats.append(
            f"Trading currency is unknown for {', '.join(unknown_currency)}; cross-currency comparability cannot be verified."
        )
    rows: dict[str, dict[str, Any]] = {}
    for metric in HISTORICAL_ORDER:
        entries = {
            ticker: (historical_by_company.get(ticker) or {}).get("historical_metrics", {}).get(metric)
            for ticker in companies
        }
        clean = {ticker: entry for ticker, entry in entries.items() if entry is not None}
        rows[metric] = build_comparison_row(
            metric,
            clean,
            companies=companies,
            accounting_relevant=False,
            extra_caveats=currency_caveats,
        )
    base = companies[0]
    relative: list[dict[str, Any]] = []
    for ticker in companies[1:]:
        base_status = (historical_by_company.get(base) or {}).get("status")
        company_status = (historical_by_company.get(ticker) or {}).get("status")
        entry: dict[str, Any] = {
            "base_company": base,
            "company": ticker,
            "status": SKIPPED,
            "reason": None,
            "relative_difference": None,
            "caveats": [],
        }
        if base_status != COMPUTED or company_status != COMPUTED:
            missing = []
            if base_status != COMPUTED:
                missing.append(base)
            if company_status != COMPUTED:
                missing.append(ticker)
            entry["reason"] = f"Historical price series is unavailable for: {', '.join(missing)}."
        else:
            summary = _summarize_relative(series_by_ticker.get(base, []), series_by_ticker.get(ticker, []))
            entry.update(summary)
            entry["base_currency"] = currencies.get(base)
            entry["company_currency"] = currencies.get(ticker)
            if entry.get("status") == COMPUTED:
                entry["caveats"].append(
                    "Returns are local-currency price returns" + (
                        " (adjusted close)" if (historical_by_company.get(base) or {}).get("price_basis") == "adjusted_close"
                        or (historical_by_company.get(ticker) or {}).get("price_basis") == "adjusted_close"
                        else " (close)"
                    ) + "; cross-currency performance is not translated into a common currency."
                )
                if currencies.get(base) and currencies.get(ticker) and currencies.get(base) != currencies.get(ticker):
                    entry["caveats"].append(
                        f"Trading currencies differ ({base}={currencies.get(base)}, {ticker}={currencies.get(ticker)}); "
                        "relative price performance does not include FX effects."
                    )
                elif not currencies.get(base) or not currencies.get(ticker):
                    unknown = [
                        name for name in (base, ticker) if not currencies.get(name)
                    ]
                    entry["caveats"].append(
                        f"Trading currency is unknown for {', '.join(unknown)}; "
                        "cross-currency comparability of relative performance cannot be verified."
                    )
        relative.append(entry)
    return {"metrics": rows, "relative_performance": relative}
