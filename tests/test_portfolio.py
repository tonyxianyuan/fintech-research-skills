"""Tests for portfolio and risk calculations."""
from __future__ import annotations

import pytest

from financial_calculator import (
    Calculator,
    InputValidationError,
    UndefinedCalculationError,
    beta,
    portfolio_return,
    portfolio_variance,
    portfolio_volatility,
    sharpe_ratio,
)

REL = 1e-12


# ---------------------------------------------------------------------------
# Portfolio return
# ---------------------------------------------------------------------------

def test_portfolio_return(envelope_check):
    result = envelope_check(portfolio_return([0.6, 0.4], [0.10, 0.15]), "portfolio_return")
    assert result["result"]["expected_return"] == pytest.approx(0.12, rel=REL)


def test_portfolio_return_negative_weight_allowed():
    result = portfolio_return([1.2, -0.2], [0.10, 0.15])
    assert result["result"]["expected_return"] == pytest.approx(1.2 * 0.10 - 0.2 * 0.15, rel=REL)


def test_portfolio_return_validation():
    with pytest.raises(InputValidationError):
        portfolio_return([0.5, 0.4], [0.10, 0.15])  # weights do not sum to 1
    with pytest.raises(InputValidationError):
        portfolio_return([0.6, 0.4], [0.10])
    with pytest.raises(InputValidationError):
        portfolio_return([], [])
    with pytest.raises(InputValidationError):
        portfolio_return([0.6, 0.4], [0.10, -1.5])


# ---------------------------------------------------------------------------
# Portfolio variance / volatility
# ---------------------------------------------------------------------------

COV_2 = [[0.04, 0.006], [0.006, 0.09]]


def test_portfolio_variance_and_volatility(envelope_check):
    var = envelope_check(portfolio_variance([0.6, 0.4], COV_2), "portfolio_variance")
    expected = 0.6 ** 2 * 0.04 + 2 * 0.6 * 0.4 * 0.006 + 0.4 ** 2 * 0.09
    assert var["result"]["variance"] == pytest.approx(expected, rel=REL)
    assert var["result"]["variance"] == pytest.approx(0.03168, rel=REL)

    vol = envelope_check(portfolio_volatility([0.6, 0.4], COV_2), "portfolio_volatility")
    assert vol["result"]["volatility"] == pytest.approx(expected ** 0.5, rel=REL)
    assert vol["result"]["volatility"] == pytest.approx(0.177988763, rel=1e-8)


def test_singular_covariance_matrix_is_valid(envelope_check):
    # Perfectly correlated assets: covariance matrix is positive semidefinite with one zero eigenvalue.
    cov = [[0.04, 0.06], [0.06, 0.09]]
    var = envelope_check(portfolio_variance([0.6, 0.4], cov), "portfolio_variance")
    expected = (0.6 * 0.2 + 0.4 * 0.3) ** 2
    assert var["result"]["variance"] == pytest.approx(expected, rel=REL)
    assert var["result"]["variance"] == pytest.approx(0.0576, rel=REL)
    vol = portfolio_volatility([0.6, 0.4], cov)["result"]["volatility"]
    assert vol == pytest.approx(0.24, rel=REL)


def test_singular_rank_one_three_asset_covariance():
    loadings = [0.2, 0.3, 0.1]
    cov = [[a * b for b in loadings] for a in loadings]
    weights = [0.5, 0.3, 0.2]
    var = portfolio_variance(weights, cov)["result"]["variance"]
    expected = (0.5 * 0.2 + 0.3 * 0.3 + 0.2 * 0.1) ** 2
    assert var == pytest.approx(expected, rel=1e-10)


def test_zero_variance_portfolio_is_handled_explicitly():
    # Asset 2 is risk-free: weights (0, 1) give a zero-variance portfolio.
    cov = [[0.04, 0.0], [0.0, 0.0]]
    assert portfolio_variance([0.0, 1.0], cov)["result"]["variance"] == 0.0
    vol = portfolio_volatility([0.0, 1.0], cov)
    assert vol["result"]["volatility"] == 0.0
    assert vol["result"]["variance"] == 0.0


def test_negative_weights_singular_covariance():
    # Long-short of two perfectly correlated assets is still a valid (non-zero) portfolio.
    cov = [[0.04, 0.06], [0.06, 0.09]]
    var = portfolio_variance([1.5, -0.5], cov)["result"]["variance"]
    expected = (1.5 * 0.2 - 0.5 * 0.3) ** 2
    assert var == pytest.approx(expected, rel=REL)


def test_non_psd_covariance_matrix_rejected():
    cov = [[0.04, 0.10], [0.10, 0.09]]  # correlation > 1 -> negative eigenvalue
    with pytest.raises(InputValidationError) as excinfo:
        portfolio_variance([0.5, 0.5], cov)
    assert "positive semidefinite" in excinfo.value.message.lower()
    assert excinfo.value.details["smallest_eigenvalue"] < 0


def test_asymmetric_covariance_matrix_rejected():
    cov = [[0.04, 0.01], [0.02, 0.09]]
    with pytest.raises(InputValidationError) as excinfo:
        portfolio_variance([0.5, 0.5], cov)
    assert "symmetric" in excinfo.value.message.lower()


def test_covariance_dimension_and_shape_validation():
    with pytest.raises(InputValidationError):
        portfolio_variance([0.5, 0.5], [[0.04]])
    with pytest.raises(InputValidationError):
        portfolio_variance([0.5, 0.5], [[0.04, 0.01], [0.01]])
    with pytest.raises(InputValidationError):
        portfolio_variance([0.5, 0.5], "not a matrix")
    with pytest.raises(InputValidationError):
        portfolio_variance([0.5, 0.5, 0.0], [[0.04, 0.01], [0.01, 0.09]])


def test_large_singular_three_asset_psd_with_negative_weights():
    # Covariance matrix with eigenvalues 0, 0.05, 0.10
    cov = [[0.05, 0.0, 0.0], [0.0, 0.05, 0.0], [0.0, 0.0, 0.0]]
    var = portfolio_variance([0.4, 0.4, 0.2], cov)["result"]["variance"]
    assert var == pytest.approx(0.16 * 0.05 + 0.16 * 0.05, rel=REL)


# ---------------------------------------------------------------------------
# Beta
# ---------------------------------------------------------------------------

def test_beta_reference(envelope_check):
    asset = [0.10, 0.05, -0.02, 0.08]
    market = [0.08, 0.04, -0.01, 0.06]
    n = len(asset)
    mean_a = sum(asset) / n
    mean_m = sum(market) / n
    cov = sum((a - mean_a) * (m - mean_m) for a, m in zip(asset, market)) / (n - 1)
    var_m = sum((m - mean_m) ** 2 for m in market) / (n - 1)
    expected = cov / var_m
    result = envelope_check(beta(asset, market), "beta")
    assert result["result"]["beta"] == pytest.approx(expected, rel=REL)
    assert result["result"]["covariance"] == pytest.approx(cov, rel=REL)
    assert result["result"]["market_variance"] == pytest.approx(var_m, rel=REL)
    assert result["result"]["observations"] == 4


def test_beta_of_identical_and_doubled_series():
    market = [0.02, -0.01, 0.03, 0.00, 0.04]
    assert beta(market, market)["result"]["beta"] == pytest.approx(1.0, rel=REL)
    doubled = [2 * x for x in market]
    assert beta(doubled, market)["result"]["beta"] == pytest.approx(2.0, rel=REL)


def test_beta_undefined_when_market_variance_zero():
    with pytest.raises(UndefinedCalculationError):
        beta([0.01, 0.02, 0.03], [0.05, 0.05, 0.05])


def test_beta_validation():
    with pytest.raises(InputValidationError):
        beta([0.01, 0.02], [0.01])
    with pytest.raises(InputValidationError):
        beta([0.01], [0.01])


# ---------------------------------------------------------------------------
# Sharpe ratio
# ---------------------------------------------------------------------------

def test_sharpe_ratio(envelope_check):
    result = envelope_check(sharpe_ratio(0.12, 0.03, 0.18), "sharpe_ratio")
    assert result["result"]["sharpe_ratio"] == pytest.approx(0.5, rel=REL)
    assert result["result"]["excess_return"] == pytest.approx(0.09, rel=REL)


def test_sharpe_ratio_negative_excess_return():
    assert sharpe_ratio(0.02, 0.03, 0.10)["result"]["sharpe_ratio"] == pytest.approx(-0.1, rel=REL)


def test_sharpe_ratio_zero_volatility_is_undefined():
    with pytest.raises(UndefinedCalculationError):
        sharpe_ratio(0.12, 0.03, 0.0)


def test_sharpe_ratio_validation():
    with pytest.raises(InputValidationError):
        sharpe_ratio(0.12, 0.03, -0.10)
    with pytest.raises(InputValidationError):
        sharpe_ratio(-1.2, 0.03, 0.10)


def test_sharpe_ratio_large_volatility_not_rejected():
    assert sharpe_ratio(0.12, 0.03, 1.5)["result"]["sharpe_ratio"] == pytest.approx(0.06, rel=REL)


def test_rate_unit_percent_converts_return_inputs_explicitly():
    inputs = {"expected_return": 12, "risk_free_rate": 3, "volatility": 18}
    literal = Calculator.calculate("sharpe_ratio", inputs)
    assert literal["result"]["sharpe_ratio"] == pytest.approx((12 - 3) / 18, rel=REL)
    converted = Calculator.calculate("sharpe_ratio", inputs, rate_unit="percent")
    assert converted["result"]["sharpe_ratio"] == pytest.approx(0.5, rel=REL)


def test_rate_unit_percent_converts_expected_returns_list():
    inputs = {"weights": [0.6, 0.4], "expected_returns": [10, 15]}
    result = Calculator.calculate("portfolio_return", inputs, rate_unit="percent")
    assert result["result"]["expected_return"] == pytest.approx(0.12, rel=REL)
    assert result["inputs"]["expected_returns"] == pytest.approx([0.10, 0.15], rel=REL)
