"""Historical price performance tests: inputs, returns, annualization, edge cases."""
from __future__ import annotations

import datetime as dt
import math
import statistics

import pytest

from sc_helpers import (
    DEFAULT_DATES,
    base_payload,
    make_snapshot,
    price_rows,
)

from financial_calculator import Calculator
from stock_comparison import StockComparator
from stock_comparison.adapters import CalculatorAdapter
from stock_comparison.analysis.performance import analyze_price_series
from stock_comparison.models import InputValidationError


def _performance_inputs(closes=None, currency="USD"):
    return {
        "ticker": "AAA",
        "file_name": None,
        "file_format": "memory",
        "source": "synthetic test data",
        "sources": ["synthetic test data"],
        "currency": currency,
        "adjustment_method": None,
        "data_timestamp": None,
        "licensing": {},
        "row_count": len(closes) if closes else 7,
        "observation_count": len(closes) if closes else 7,
        "status": "ok",
    }


def _rows(closes, currency="USD", include_adjusted=False, adjusted=None):
    return [
        {
            "row_index": index + 1, "ticker": "AAA", "date": date, "open": None, "high": None,
            "low": None, "close": close, "adjusted_close": (adjusted[index] if adjusted else None),
            "volume": None, "currency": currency, "source": "synthetic test data", "adjustment_method": None,
        }
        for index, (date, close) in enumerate(zip(DEFAULT_DATES[: len(closes)], closes))
    ]


def _series_metrics(closes, *, risk_free_rate=0.04, annualization_periods=252, use_adjusted_close=False, adjusted=None):
    result = analyze_price_series(
        _rows(closes, include_adjusted=adjusted is not None and use_adjusted_close, adjusted=adjusted),
        _performance_inputs(closes),
        ticker="AAA",
        use_adjusted_close=use_adjusted_close,
        annualization_periods=annualization_periods,
        risk_free_rate=risk_free_rate,
        calculator=CalculatorAdapter(),
    )
    return result


def test_simple_and_log_returns_cumulative_annualized_volatility_drawdown():
    closes = [30.0, 31.0, 30.5, 32.0, 31.5, 32.5, 33.0]
    result = _series_metrics(closes)
    assert result["status"] == "computed"
    internal = result["_internal"]
    returns = internal["returns"]
    assert len(returns) == 6

    simple = [closes[i] / closes[i - 1] - 1.0 for i in range(1, len(closes))]
    log_returns = [math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes))]
    for item, expected_simple, expected_log in zip(returns, simple, log_returns):
        assert item["simple"] == pytest.approx(expected_simple)
        assert item["log"] == pytest.approx(expected_log)

    historical = result["historical_metrics"]
    cumulative = closes[-1] / closes[0] - 1.0
    assert historical["cumulative_return"]["status"] == "computed"
    assert historical["cumulative_return"]["value"] == pytest.approx(cumulative)
    days = (dt.date.fromisoformat(DEFAULT_DATES[6]) - dt.date.fromisoformat(DEFAULT_DATES[0])).days
    assert days == 8
    annualized = (1.0 + cumulative) ** (365.25 / days) - 1.0
    assert historical["annualized_return"]["value"] == pytest.approx(annualized)
    assert historical["annualized_return"]["inputs"]["calendar_days"] == days

    risk = result["risk_metrics"]
    periodic_vol = statistics.stdev(simple)
    expected_vol = periodic_vol * math.sqrt(252)
    assert risk["annualized_volatility"]["value"] == pytest.approx(expected_vol)
    assert risk["annualized_volatility"]["window"]["annualization_periods"] == 252

    expected_drawdown = 1.0 - 30.5 / 31.0
    assert risk["max_drawdown"]["value"] == pytest.approx(expected_drawdown)
    assert risk["max_drawdown"]["peak_date"] == "2025-01-03"
    assert risk["max_drawdown"]["trough_date"] == "2025-01-06"

    expected_sharpe = Calculator.calculate(
        "sharpe_ratio",
        {"expected_return": annualized, "risk_free_rate": 0.04, "volatility": expected_vol},
    )["result"]["sharpe_ratio"]
    assert risk["sharpe_ratio"]["status"] == "computed"
    assert risk["sharpe_ratio"]["value"] == pytest.approx(expected_sharpe)
    assert risk["sharpe_ratio"]["calculator"] == "sharpe_ratio"


def test_annualization_periods_is_a_recorded_convention():
    closes = [30.0, 31.0, 30.5, 32.0, 31.5, 32.5, 33.0]
    result_252 = _series_metrics(closes, annualization_periods=252)
    result_52 = _series_metrics(closes, annualization_periods=52)
    vol_252 = result_252["risk_metrics"]["annualized_volatility"]["value"]
    vol_52 = result_52["risk_metrics"]["annualized_volatility"]["value"]
    assert vol_52 == pytest.approx(vol_252 * math.sqrt(52) / math.sqrt(252))
    assert result_52["risk_metrics"]["annualized_volatility"]["window"]["annualization_periods"] == 52


def test_charpe_skipped_without_risk_free_rate_and_with_zero_volatility():
    closes = [30.0, 31.0, 30.5, 32.0]
    result = _series_metrics(closes, risk_free_rate=None)
    sharpe = result["risk_metrics"]["sharpe_ratio"]
    assert sharpe["status"] == "skipped"
    assert "Risk-free rate was not supplied" in sharpe["reason"]

    flat = _series_metrics([30.0, 30.0, 30.0, 30.0, 30.0])
    assert flat["risk_metrics"]["annualized_volatility"]["status"] == "computed"
    assert flat["risk_metrics"]["annualized_volatility"]["value"] == pytest.approx(0.0)
    flat_sharpe = flat["risk_metrics"]["sharpe_ratio"]
    assert flat_sharpe["status"] == "skipped"
    assert "zero" in flat_sharpe["reason"].lower() or "undefined" in flat_sharpe["reason"].lower()
    # Max drawdown is still computed.
    assert flat["risk_metrics"]["max_drawdown"]["value"] == pytest.approx(0.0)


def test_insufficient_observations_are_skipped_with_reasons():
    one = _series_metrics([30.0])
    assert one["status"] == "skipped"
    assert "At least two valid close observations" in one["reason"]
    assert all(entry["status"] == "skipped" for entry in one["historical_metrics"].values())
    assert all(entry["status"] == "skipped" for entry in one["risk_metrics"].values())

    two = _series_metrics([30.0, 31.0])
    assert two["historical_metrics"]["cumulative_return"]["status"] == "computed"
    assert two["risk_metrics"]["annualized_volatility"]["status"] == "skipped"
    assert "two returns" in two["risk_metrics"]["annualized_volatility"]["reason"]
    assert two["risk_metrics"]["sharpe_ratio"]["status"] == "skipped"


def test_missing_price_is_omitted_without_forward_fill():
    closes = [30.0, 31.0, None, 32.0, 31.5, 32.5, 33.0]
    rows = _rows([value if value is not None else 1.0 for value in closes])
    rows[2]["close"] = None
    result = analyze_price_series(
        rows, _performance_inputs([30.0, 31.0, 32.0, 31.5, 32.5, 33.0]),
        ticker="AAA", risk_free_rate=0.04, calculator=CalculatorAdapter(),
    )
    assert result["status"] == "computed"
    window = result["historical_metrics"]["cumulative_return"]["window"]
    assert window["observations"] == 6
    assert window["skipped_missing_rows"] == 1
    assert result["historical_metrics"]["cumulative_return"]["value"] == pytest.approx(33.0 / 30.0 - 1.0)
    first_returns = result["_internal"]["returns"]
    # Return after gap is computed 32/31 - 1 (multi-day return, no fill).
    assert first_returns[1]["simple"] == pytest.approx(32.0 / 31.0 - 1.0)


def test_adjusted_close_requires_explicit_opt_in_and_tracks_method():
    closes = [30.0, 31.0, 30.5, 32.0]
    adjusted = [29.0, 30.0, 29.5, 31.0]
    default_result = _series_metrics(closes)
    assert default_result["historical_metrics"]["cumulative_return"]["value"] == pytest.approx(32.0 / 30.0 - 1.0)
    assert default_result["historical_metrics"]["cumulative_return"]["price_basis"] == "close"

    rows = _rows(closes, include_adjusted=True, adjusted=adjusted)
    metadata = _performance_inputs(closes)
    metadata["adjustment_method"] = "synthetic split-adjusted"
    adjusted_result = analyze_price_series(
        rows, metadata, ticker="AAA", use_adjusted_close=True, risk_free_rate=0.04, calculator=CalculatorAdapter(),
    )
    cumulative = adjusted_result["historical_metrics"]["cumulative_return"]
    assert cumulative["price_basis"] == "adjusted_close"
    assert cumulative["value"] == pytest.approx(31.0 / 29.0 - 1.0)
    assert any("synthetic split-adjusted" in assumption for assumption in cumulative["assumptions"])

    no_adjusted = analyze_price_series(
        _rows(closes, include_adjusted=False), metadata, ticker="AAA",
        use_adjusted_close=True, risk_free_rate=0.04, calculator=CalculatorAdapter(),
    )
    assert no_adjusted["status"] == "skipped"
    assert "adjusted close" in no_adjusted["reason"]
    assert no_adjusted["historical_metrics"]["cumulative_return"]["status"] == "skipped"


def test_risk_free_rate_validation():
    comparator = StockComparator()
    prices = {"AAA": price_rows("AAA"), "BBB": price_rows("BBB", closes=[20.0, 20.4, 20.1, 20.8, 20.5, 21.0, 21.2])}
    with pytest.raises(InputValidationError) as excinfo:
        comparator.compare(["AAA", "BBB"], market_data={"prices": prices}, mode="historical_performance", risk_free_rate=-1.0)
    assert excinfo.value.code == "invalid_risk_free_rate"
    with pytest.raises(InputValidationError) as second:
        comparator.compare(["AAA", "BBB"], market_data={"prices": prices}, mode="historical_performance", risk_free_rate="4%")
    assert second.value.code == "invalid_risk_free_rate"


def test_invalid_annualization_periods_rejected():
    with pytest.raises(InputValidationError) as excinfo:
        StockComparator(annualization_periods=0)
    assert excinfo.value.code == "invalid_options"
    with pytest.raises(InputValidationError) as second:
        StockComparator().compare(
            ["AAA", "BBB"],
            market_data={"prices": {"AAA": price_rows("AAA"), "BBB": price_rows("BBB")}},
            mode="historical_performance",
            options={"annualization_periods": 12.5},
        )
    assert second.value.code == "invalid_options"


def test_historical_mode_runs_without_financial_statements(comparator):
    prices = {
        "AAA": price_rows("AAA"),
        "BBB": price_rows("BBB", closes=[20.0, 20.5, 20.1, 20.8, 20.6, 21.0, 21.2]),
    }
    result = comparator.compare(
        ["AAA", "BBB"],
        market_data={"prices": prices, "risk_free_rate": 0.03},
        mode="performance",  # alias for historical_performance
    )
    assert result["mode"] == "historical_performance"
    assert result["analysis_scope"] == {
        "fundamentals": False, "valuation": False,
        "historical_performance": True, "risk": True,
    }
    assert result["financial_metrics"] == {}
    assert result["financial_comparisons"] == {}
    assert result["valuation_metrics"] == {}
    assert result["valuation_comparisons"] == {}
    assert result["historical_performance_metrics"]["AAA"]["status"] == "computed"
    assert result["historical_comparisons"]["metrics"]["cumulative_return"]["status"] == "computed"
    assert result["risk_metrics"]["AAA"]["annualized_volatility"]["status"] == "computed"
    assert result["risk_metrics"]["AAA"]["sharpe_ratio"]["status"] == "computed"
    assert result["reporting_periods"]["status"] == "not_applicable"


def test_historical_mode_requires_prices_and_warns_on_unused_financial_data(comparator, payload_aaa, payload_bbb):
    with pytest.raises(InputValidationError) as excinfo:
        comparator.compare(["AAA", "BBB"], mode="historical_performance")
    assert excinfo.value.code == "missing_price_data"

    result = comparator.compare(
        ["AAA", "BBB"],
        financial_data={"AAA": payload_aaa, "BBB": payload_bbb},
        market_data={"prices": {"AAA": price_rows("AAA"), "BBB": price_rows("BBB")}},
        mode="historical_performance",
    )
    assert any("financial_data was supplied" in warning for warning in result["warnings"])
    assert result["financial_metrics"] == {}


def test_auto_mode_with_only_prices_is_historical(comparator):
    result = comparator.compare(
        ["AAA", "BBB"],
        market_data={"prices": {"AAA": price_rows("AAA"), "BBB": price_rows("BBB")}},
    )
    assert result["mode"] == "historical_performance"
    assert result["analysis_scope"]["fundamentals"] is False


def test_no_price_data_for_one_company_is_skipped_with_reason(comparator):
    result = comparator.compare(
        ["AAA", "BBB"],
        market_data={"prices": {"AAA": price_rows("AAA")}},
        mode="historical_performance",
    )
    bbb = result["historical_performance_metrics"]["BBB"]
    assert bbb["status"] == "skipped"
    assert "No historical price data was supplied for BBB" in bbb["reason"]
    assert all(entry["status"] == "skipped" for entry in bbb["metrics"].values())
    row = result["historical_comparisons"]["metrics"]["cumulative_return"]
    assert row["status"] == "incomplete"
    assert "BBB" in row["reason"]
    assert any(item["scope"] == "price_history" and item["ticker"] == "BBB" for item in result["missing_data"])


def test_invalid_price_series_becomes_invalid_input(comparator):
    bad = price_rows("AAA", closes=[30.0, 0.0, 32.0, 33.0, 34.0, 35.0, 36.0])
    good = price_rows("BBB", closes=[20.0, 20.4, 20.1, 20.8, 20.5, 21.0, 21.2])
    result = comparator.compare(
        ["AAA", "BBB"],
        market_data={"prices": {"AAA": bad, "BBB": good}},
        mode="historical_performance",
    )
    bundle = result["historical_performance_metrics"]["AAA"]
    assert bundle["status"] == "invalid_input"
    assert "non_positive_price" in bundle["reason"] or "strictly positive" in bundle["reason"]
    assert result["risk_metrics"]["AAA"]["annualized_volatility"]["status"] == "invalid_input"
    assert result["historical_performance_metrics"]["BBB"]["status"] == "computed"
    assert any(item["code"] == "non_positive_price" for item in result["validation"]["issues"])


def test_mixed_currency_price_series_is_invalid_input(comparator):
    rows = price_rows("AAA", currency="USD")
    rows[1]["currency"] = "HKD"
    result = comparator.compare(
        ["AAA", "BBB"],
        market_data={"prices": {"AAA": rows, "BBB": price_rows("BBB")}},
        mode="historical_performance",
    )
    assert result["historical_performance_metrics"]["AAA"]["status"] == "invalid_input"
    assert any(item["code"] == "mixed_currency" for item in result["validation"]["issues"])


def test_price_currency_defaults_to_snapshot_currency(comparator, payload_aaa, payload_bbb):
    rows = price_rows("AAA", currency=None)
    for row in rows:
        row.pop("currency")
    result = comparator.compare(
        ["AAA", "BBB"],
        financial_data={"AAA": payload_aaa, "BBB": payload_bbb},
        market_data={
            "snapshots": {"AAA": make_snapshot(currency="USD"), "BBB": make_snapshot(ticker="BBB", price=20.0)},
            "prices": {"AAA": rows, "BBB": price_rows("BBB")},
        },
    )
    assert result["historical_performance_metrics"]["AAA"]["currency"] == "USD"
    assert not any(item["code"] == "missing_currency" and item.get("ticker") == "AAA" for item in result["validation"]["issues"])


def test_minimal_date_ticker_close_without_currency_still_computes_basic_returns(comparator):
    minimal_a = [{"date": d, "ticker": "AAA", "close": c} for d, c in zip(DEFAULT_DATES, [30.0, 31.0, 30.5, 32.0, 31.5, 32.5, 33.0])]
    minimal_b = [{"date": d, "ticker": "BBB", "close": c} for d, c in zip(DEFAULT_DATES, [20.0, 20.5, 20.1, 20.8, 20.6, 21.0, 21.2])]
    result = comparator.compare(
        ["AAA", "BBB"],
        market_data={"prices": {"AAA": minimal_a, "BBB": minimal_b}},
        mode="historical_performance",
    )
    assert result["historical_performance_metrics"]["AAA"]["status"] == "computed"
    assert result["historical_performance_metrics"]["AAA"]["currency"] is None
    assert any(item["code"] == "missing_currency" for item in result["validation"]["issues"])
    assert result["historical_comparisons"]["metrics"]["cumulative_return"]["values"]["AAA"] == pytest.approx(0.1)


def test_adjusted_close_selection_via_options_and_data_sources(comparator):
    rows_a = price_rows("AAA", closes=[30.0, 31.0, 30.5, 32.0, 31.5, 32.5, 33.0], include_adjusted=True, adjusted=[29.0, 30.0, 29.5, 31.0, 30.5, 31.5, 32.0], adjustment_method="synthetic split-adjusted")
    rows_b = price_rows("BBB", closes=[20.0, 20.5, 20.1, 20.8, 20.6, 21.0, 21.2], include_adjusted=True, adjusted=[19.0, 19.5, 19.1, 19.8, 19.6, 20.0, 20.2], adjustment_method="synthetic split-adjusted")
    result = comparator.compare(
        ["AAA", "BBB"],
        market_data={"prices": {"AAA": rows_a, "BBB": rows_b}},
        mode="historical_performance",
        options={"use_adjusted_close": True},
    )
    bundle = result["historical_performance_metrics"]["AAA"]
    assert bundle["price_basis"] == "adjusted_close"
    assert bundle["metrics"]["cumulative_return"]["value"] == pytest.approx(32.0 / 29.0 - 1.0)
    assert any("synthetic split-adjusted" in item for item in bundle["metrics"]["cumulative_return"]["assumptions"])
    assert result["data_sources"]["price_history"]["AAA"]["adjustment_method"] == "synthetic split-adjusted"
    assert result["options"]["use_adjusted_close"] is True


def test_relative_performance_aligns_common_dates_and_flags_currency(comparator):
    dates_a = DEFAULT_DATES[:5]
    dates_b = [DEFAULT_DATES[0], DEFAULT_DATES[1], DEFAULT_DATES[3], DEFAULT_DATES[4]]
    prices = {
        "AAA": price_rows("AAA", closes=[30.0, 31.0, 30.5, 32.0, 33.0], dates=dates_a, currency="USD"),
        "BBB": price_rows("BBB", closes=[20.0, 21.0, 22.0, 23.0], dates=dates_b, currency="HKD"),
    }
    result = comparator.compare(
        ["AAA", "BBB"],
        market_data={"prices": prices},
        mode="historical_performance",
    )
    relative = result["historical_comparisons"]["relative_performance"]
    assert len(relative) == 1
    item = relative[0]
    assert item["status"] == "computed"
    assert item["common_start"] == dates_b[0]
    assert item["common_end"] == dates_b[-1]
    assert item["common_observations"] == 4
    assert item["base_cumulative_return"] == pytest.approx(33.0 / 30.0 - 1.0)
    assert item["company_cumulative_return"] == pytest.approx(23.0 / 20.0 - 1.0)
    assert item["relative_difference"] == pytest.approx((23.0 / 20.0) - (33.0 / 30.0))
    assert any("Trading currencies differ" in caveat for caveat in item["caveats"])
    assert any("local-currency" in caveat for caveat in item["caveats"])


def test_relative_performance_skipped_without_common_dates(comparator):
    prices = {
        "AAA": price_rows("AAA", dates=["2025-01-02", "2025-01-03", "2025-01-06"]),
        "BBB": price_rows("BBB", dates=["2025-02-03", "2025-02-04", "2025-02-05"]),
    }
    result = comparator.compare(
        ["AAA", "BBB"],
        market_data={"prices": prices},
        mode="historical_performance",
    )
    item = result["historical_comparisons"]["relative_performance"][0]
    assert item["status"] == "skipped"
    assert "common observation dates" in item["reason"]


def test_auto_mode_with_financial_and_prices_runs_both_without_mutation(comparator, payload_aaa, payload_bbb):
    result = comparator.compare(
        ["AAA", "BBB"],
        financial_data={"AAA": payload_aaa, "BBB": payload_bbb},
        market_data={"prices": {"AAA": price_rows("AAA"), "BBB": price_rows("BBB")}},
    )
    assert result["mode"] == "fundamentals_and_historical_performance"
    assert result["analysis_scope"] == {
        "fundamentals": True, "valuation": True,
        "historical_performance": True, "risk": True,
    }
    assert result["historical_performance_metrics"]["AAA"]["status"] == "computed"
    assert result["financial_metrics"]["AAA"]["status"] == "computed"
