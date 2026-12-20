"""Risk comparison tests: correlation, beta, calendar alignment and edge cases."""
from __future__ import annotations

import math

import pytest

from sc_helpers import DEFAULT_DATES, benchmark_rows, price_rows

from financial_calculator import Calculator
from stock_comparison.analysis.performance import aligned_returns, pearson_correlation
from stock_comparison.models import InputValidationError


def _historical(comparator, prices, **kwargs):
    return comparator.compare(
        list(prices.keys()),
        market_data={"prices": prices, **kwargs.pop("extra_market", {})},
        mode="historical_performance",
        **kwargs,
    )


def test_pairwise_correlation_perfect_comovement(comparator):
    # B moves in exact proportion to A, so aligned simple returns are identical.
    a_closes = [100.0, 110.0, 99.0, 108.9]
    b_closes = [50.0, 55.0, 49.5, 54.45]
    prices = {
        "AAA": price_rows("AAA", closes=a_closes, dates=DEFAULT_DATES[:4]),
        "BBB": price_rows("BBB", closes=b_closes, dates=DEFAULT_DATES[:4]),
    }
    result = _historical(comparator, prices)
    correlations = result["risk_comparisons"]["correlations"]
    assert len(correlations) == 1
    entry = correlations[0]
    assert entry["pair"] == ["AAA", "BBB"]
    assert entry["status"] == "computed"
    assert entry["value"] == pytest.approx(1.0)
    assert entry["observations"] == {"price_observations": 4, "return_observations": 3}
    assert entry["window"] == {"start_date": DEFAULT_DATES[0], "end_date": DEFAULT_DATES[3]}
    assert entry["formula"]


def test_correlation_aligns_different_trading_calendars(comparator):
    dates_a = DEFAULT_DATES[:5]
    dates_b = [DEFAULT_DATES[0], DEFAULT_DATES[1], DEFAULT_DATES[3], DEFAULT_DATES[4]]
    a_closes = [100.0, 110.0, 120.0, 110.0, 120.0]
    b_closes = [50.0, 55.0, 47.5, 52.0]  # common-date returns: +10%, 47.5/55-1, 52/47.5-1
    prices = {
        "AAA": price_rows("AAA", closes=a_closes, dates=dates_a),
        "BBB": price_rows("BBB", closes=b_closes, dates=dates_b),
    }
    result = _historical(comparator, prices)
    entry = result["risk_comparisons"]["correlations"][0]
    assert entry["status"] == "computed"
    assert entry["observations"]["price_observations"] == 4
    assert entry["observations"]["return_observations"] == 3
    assert entry["window"] == {"start_date": dates_b[0], "end_date": dates_b[-1]}
    # Manual expected returns on common dates D1, D2, D4, D5.
    a_returns = [110.0 / 100.0 - 1, 110.0 / 110.0 - 1, 120.0 / 110.0 - 1]
    b_returns = [55.0 / 50.0 - 1, 47.5 / 55.0 - 1, 52.0 / 47.5 - 1]
    assert entry["value"] == pytest.approx(pearson_correlation(a_returns, b_returns))


def test_aligned_returns_helper_requires_three_common_dates():
    series_a = [(DEFAULT_DATES[0], 10.0), (DEFAULT_DATES[1], 11.0)]
    series_b = [(DEFAULT_DATES[0], 20.0), (DEFAULT_DATES[1], 21.0)]
    aligned = aligned_returns(series_a, series_b)
    assert aligned["status"] == "skipped"
    assert "three common observation dates" in aligned["reason"]
    assert aligned["info"]["price_observations"] == 2

    zero_variance = aligned_returns(
        [(DEFAULT_DATES[0], 10.0), (DEFAULT_DATES[1], 10.0), (DEFAULT_DATES[2], 10.0)],
        [(DEFAULT_DATES[0], 20.0), (DEFAULT_DATES[1], 21.0), (DEFAULT_DATES[2], 22.0)],
    )
    assert zero_variance["status"] == "computed"
    assert pearson_correlation(zero_variance["returns_a"], zero_variance["returns_b"]) is None


def test_zero_variance_correlation_is_skipped(comparator):
    prices = {
        "AAA": price_rows("AAA", closes=[30.0, 30.0, 30.0, 30.0, 30.0]),
        "BBB": price_rows("BBB", closes=[20.0, 21.0, 20.0, 22.0, 21.5]),
    }
    result = _historical(comparator, prices)
    entry = result["risk_comparisons"]["correlations"][0]
    assert entry["status"] == "skipped"
    assert "zero variance" in entry["reason"]


def test_correlation_skipped_when_one_series_missing(comparator):
    result = comparator.compare(
        ["AAA", "BBB"],
        market_data={"prices": {"AAA": price_rows("AAA")}},
        mode="historical_performance",
    )
    entry = result["risk_comparisons"]["correlations"][0]
    assert entry["status"] == "skipped"
    assert "BBB" in entry["reason"]


def test_beta_matches_financial_calculator(comparator):
    a_closes = [30.0, 31.0, 30.5, 32.0, 31.5, 32.5, 33.0]
    bench_closes = [100.0, 101.0, 100.5, 102.0, 101.8, 103.0, 104.0]
    prices = {"AAA": price_rows("AAA", closes=a_closes)}
    benchmarks = {"AAA": benchmark_rows(bench_closes)}
    # Need two companies for compare(); give BBB its own series without benchmark.
    prices["BBB"] = price_rows("BBB", closes=[20.0, 20.5, 20.1, 20.8, 20.6, 21.0, 21.2])
    result = comparator.compare(
        ["AAA", "BBB"],
        market_data={"prices": prices, "benchmarks": benchmarks},
        mode="historical_performance",
    )
    asset_returns = [a_closes[i] / a_closes[i - 1] - 1 for i in range(1, len(a_closes))]
    market_returns = [bench_closes[i] / bench_closes[i - 1] - 1 for i in range(1, len(bench_closes))]
    expected = Calculator.calculate("beta", {"asset_returns": asset_returns, "market_returns": market_returns})["result"]["beta"]
    beta = result["risk_metrics"]["AAA"]["beta"]
    assert beta["status"] == "computed"
    assert beta["value"] == pytest.approx(expected)
    assert beta["calculator"] == "beta"
    assert beta["method"] == "calculator"
    assert beta["benchmark_ticker"] == "BMK1"
    assert beta["window"]["price_observations"] == 7
    assert beta["window"]["return_observations"] == 6
    assert beta["inputs"]["observations"] == 6

    bbb_beta = result["risk_metrics"]["BBB"]["beta"]
    assert bbb_beta["status"] == "skipped"
    assert "No benchmark price history was supplied for BBB" in bbb_beta["reason"]
    row = result["risk_comparisons"]["metrics"]["beta"]
    assert row["status"] == "incomplete"
    assert row["values"]["AAA"] is not None
    assert row["values"]["BBB"] is None
    assert "BBB" in row["reason"]


def test_beta_uses_common_dates_with_benchmark(comparator):
    dates_a = DEFAULT_DATES[:5]
    dates_bmk = [DEFAULT_DATES[0], DEFAULT_DATES[1], DEFAULT_DATES[3], DEFAULT_DATES[4]]
    a_closes = [30.0, 31.0, 31.5, 32.0, 33.0]
    bmk_closes = [100.0, 101.0, 102.0, 104.0]
    result = comparator.compare(
        ["AAA", "BBB"],
        market_data={
            "prices": {
                "AAA": price_rows("AAA", closes=a_closes, dates=dates_a),
                "BBB": price_rows("BBB", closes=[20.0, 20.5, 20.1, 20.8, 20.6], dates=dates_a),
            },
            "benchmarks": {"AAA": benchmark_rows(bmk_closes, dates=dates_bmk)},
        },
        mode="historical_performance",
    )
    beta = result["risk_metrics"]["AAA"]["beta"]
    assert beta["status"] == "computed"
    assert beta["window"]["price_observations"] == 4
    asset_returns = [31.0 / 30.0 - 1, 32.0 / 31.0 - 1, 33.0 / 32.0 - 1]
    market_returns = [101.0 / 100.0 - 1, 102.0 / 101.0 - 1, 104.0 / 102.0 - 1]
    expected = Calculator.calculate("beta", {"asset_returns": asset_returns, "market_returns": market_returns})["result"]["beta"]
    assert beta["value"] == pytest.approx(expected)


def test_beta_skipped_for_constant_benchmark(comparator):
    prices = {
        "AAA": price_rows("AAA", closes=[30.0, 31.0, 30.5, 32.0, 31.5]),
        "BBB": price_rows("BBB", closes=[20.0, 20.5, 20.1, 20.8, 20.6]),
    }
    flat_benchmark = benchmark_rows([100.0, 100.0, 100.0, 100.0, 100.0], dates=DEFAULT_DATES[:5])
    result = comparator.compare(
        ["AAA", "BBB"],
        market_data={"prices": prices, "benchmarks": {"AAA": flat_benchmark}},
        mode="historical_performance",
    )
    beta = result["risk_metrics"]["AAA"]["beta"]
    assert beta["status"] == "skipped"
    assert "zero variance" in beta["reason"] or "constant" in beta["reason"]


def test_invalid_benchmark_series_skips_beta(comparator):
    prices = {
        "AAA": price_rows("AAA", closes=[30.0, 31.0, 30.5, 32.0, 31.5]),
        "BBB": price_rows("BBB", closes=[20.0, 20.5, 20.1, 20.8, 20.6]),
    }
    bad_benchmark = benchmark_rows([100.0, 0.0, 100.0, 101.0, 102.0], dates=DEFAULT_DATES[:5])
    result = comparator.compare(
        ["AAA", "BBB"],
        market_data={"prices": prices, "benchmarks": {"AAA": bad_benchmark}},
        mode="historical_performance",
    )
    beta = result["risk_metrics"]["AAA"]["beta"]
    assert beta["status"] == "skipped"
    assert "unavailable" in beta["reason"]
    assert any("benchmark for AAA" in warning for warning in result["warnings"])


def test_benchmarks_validation_and_unused_keys(comparator):
    prices = {"AAA": price_rows("AAA"), "BBB": price_rows("BBB")}
    with pytest.raises(InputValidationError) as excinfo:
        comparator.compare(
            ["AAA", "BBB"],
            market_data={"prices": prices, "benchmarks": ["not-a-mapping"]},
            mode="historical_performance",
        )
    assert excinfo.value.code == "invalid_benchmark_data"

    result = comparator.compare(
        ["AAA", "BBB"],
        market_data={"prices": prices, "benchmarks": {"ZZZ": benchmark_rows()}},
        mode="historical_performance",
    )
    assert any("Ignored market_data['benchmarks'] entry 'ZZZ'" in warning for warning in result["warnings"])
    assert result["data_sources"]["benchmarks"]["AAA"]["status"] == "unavailable"


def test_three_companies_produce_three_correlations_and_risk_rows(comparator):
    prices = {
        "AAA": price_rows("AAA", closes=[30.0, 31.0, 30.5, 32.0, 31.5]),
        "BBB": price_rows("BBB", closes=[20.0, 20.5, 20.1, 20.8, 20.6]),
        "CCC": price_rows("CCC", closes=[10.0, 10.1, 10.0, 10.4, 10.2]),
    }
    result = comparator.compare(
        ["AAA", "BBB", "CCC"],
        market_data={"prices": prices},
        mode="historical_performance",
    )
    correlations = result["risk_comparisons"]["correlations"]
    assert [item["pair"] for item in correlations] == [["AAA", "BBB"], ["AAA", "CCC"], ["BBB", "CCC"]]
    assert all(item["status"] == "computed" for item in correlations)
    for metric in ("annualized_volatility", "max_drawdown", "sharpe_ratio", "beta"):
        row = result["risk_comparisons"]["metrics"][metric]
        assert set(row["values"]) == {"AAA", "BBB", "CCC"}
    # Sharpe is skipped without a risk-free rate, beta skipped without benchmarks.
    assert result["risk_comparisons"]["metrics"]["sharpe_ratio"]["status"] == "skipped"
    assert result["risk_comparisons"]["metrics"]["beta"]["status"] == "skipped"
    assert result["risk_comparisons"]["metrics"]["annualized_volatility"]["status"] == "computed"
