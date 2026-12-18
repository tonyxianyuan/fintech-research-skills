"""Portfolio and risk calculations.

Conventions
-----------
Returns, expected returns and volatilities are decimals (10% -> 0.10) for
a stated horizon (normally annual). Covariance matrices are expressed in
the same return units, so portfolio variance is in squared return units.

Covariance matrices must be symmetric and positive semidefinite (PSD).
Positive *semi*definiteness is sufficient: valid singular covariance
matrices (for example perfectly correlated assets or a redundant asset)
are accepted. Zero-variance portfolios are valid; volatility is 0 and
the Sharpe ratio is explicitly undefined in that case.
"""
from __future__ import annotations

import math

from .core import (
    InputValidationError,
    UndefinedCalculationError,
    as_number,
    as_square_matrix,
    as_vector,
    clean_float,
    make_result,
    require_nonnegative,
    require_rate,
)

_WEIGHT_SUM_TOLERANCE = 1e-6
_SYMMETRY_TOLERANCE = 1e-8
_PSD_TOLERANCE = 1e-8

_F_PORTFOLIO_RETURN = "E[Rp] = sum_i w_i * E[R_i]"
_A_PORTFOLIO_RETURN = [
    "weights must sum to 1 (tolerance 1e-6); negative weights represent short positions.",
    "expected_returns are decimal returns for the same horizon as the weights (normally annual).",
    "No transaction costs, taxes, leverage limits or borrowing constraints are applied.",
]

_F_PORTFOLIO_VARIANCE = "Var(Rp) = w^T * Sigma * w = sum_i sum_j w_i * w_j * Cov(R_i, R_j)"
_A_PORTFOLIO_VARIANCE = [
    "weights must sum to 1 (tolerance 1e-6); negative weights represent short positions.",
    "covariance_matrix must be square, symmetric and positive semidefinite (singular PSD matrices are allowed).",
    "Returns are decimals for one common horizon; variance is in squared return units for that horizon.",
    "No transaction costs, taxes or estimation error adjustments are modelled.",
]

_F_PORTFOLIO_VOLATILITY = "sigma_p = sqrt(w^T * Sigma * w)"
_A_PORTFOLIO_VOLATILITY = [
    "weights must sum to 1 (tolerance 1e-6); negative weights represent short positions.",
    "covariance_matrix must be square, symmetric and positive semidefinite (singular PSD matrices are allowed).",
    "Volatility is the square root of portfolio variance in decimal return units; a zero-variance portfolio returns 0.",
]

_F_BETA = "beta = Cov(R_a, R_m) / Var(R_m), using sample statistics with n - 1 degrees of freedom"
_A_BETA = [
    "asset_returns and market_returns are equal-length decimal return series for the same periods.",
    "Sample covariance and variance both use n - 1 degrees of freedom; their ratio is identical to the population version.",
    "Market variance must be strictly positive; a constant market return series makes beta undefined.",
    "Beta is a statistical estimate and is not adjusted for estimation error, thin trading or leverage.",
]

_F_SHARPE = "Sharpe ratio = (E[Rp] - Rf) / sigma_p"
_A_SHARPE = [
    "expected_return, risk_free_rate and volatility are decimals for the same horizon (normally annual).",
    "volatility must be strictly positive; the Sharpe ratio is undefined for a zero-volatility portfolio.",
    "No annualisation is applied inside this function: supply inputs already expressed on the desired horizon.",
    "Assumes a single risky portfolio and a constant risk-free rate; no skewness or kurtosis adjustment is made.",
]


def _jacobi_eigenvalues(matrix):
    """Eigenvalues of a real symmetric matrix via cyclic Jacobi rotations."""
    n = len(matrix)
    a = [row[:] for row in matrix]
    scale = max(1.0, max(abs(a[i][i]) for i in range(n)))
    for _sweep in range(100):
        off = 0.0
        for i in range(n):
            for j in range(i + 1, n):
                off += a[i][j] * a[i][j]
        if off <= 1e-30 * scale * scale:
            break
        for p in range(n - 1):
            for q in range(p + 1, n):
                apq = a[p][q]
                if abs(apq) < 1e-300:
                    continue
                theta = (a[q][q] - a[p][p]) / (2.0 * apq)
                sign = 1.0 if theta >= 0.0 else -1.0
                t = sign / (abs(theta) + math.sqrt(theta * theta + 1.0))
                c = 1.0 / math.sqrt(t * t + 1.0)
                s = t * c
                for k in range(n):
                    if k != p and k != q:
                        akp = a[k][p]
                        akq = a[k][q]
                        a[k][p] = a[p][k] = c * akp - s * akq
                        a[k][q] = a[q][k] = s * akp + c * akq
                app = a[p][p]
                aqq = a[q][q]
                a[p][p] = c * c * app - 2.0 * s * c * apq + s * s * aqq
                a[q][q] = s * s * app + 2.0 * s * c * apq + c * c * aqq
                a[p][q] = a[q][p] = 0.0
    return [a[i][i] for i in range(n)]


def _validate_weights(weights):
    w = as_vector("weights", weights, min_length=1)
    total = sum(w)
    if abs(total - 1.0) > _WEIGHT_SUM_TOLERANCE:
        raise InputValidationError(
            f"Portfolio weights must sum to 1 (got {total}).",
            hint="Normalise the weights so they sum to 1; negative weights are allowed for short positions.",
            details={"sum_of_weights": total},
        )
    return w


def _validate_covariance(weights, covariance_matrix):
    w = _validate_weights(weights)
    cov = as_square_matrix("covariance_matrix", covariance_matrix)
    n = len(w)
    if len(cov) != n:
        raise InputValidationError(
            f"covariance_matrix must be {n}x{n} to match {n} weights, got {len(cov)}x{len(cov)}."
        )
    for i in range(n):
        for j in range(i + 1, n):
            scale = max(1.0, abs(cov[i][j]), abs(cov[j][i]))
            if abs(cov[i][j] - cov[j][i]) > _SYMMETRY_TOLERANCE * scale:
                raise InputValidationError(
                    "covariance_matrix must be symmetric: "
                    f"covariance_matrix[{i}][{j}]={cov[i][j]} but covariance_matrix[{j}][{i}]={cov[j][i]}."
                )
    # Symmetrise numerically before eigen-decomposition.
    sym = [[0.5 * (cov[i][j] + cov[j][i]) for j in range(n)] for i in range(n)]
    eigenvalues = _jacobi_eigenvalues(sym)
    scale = max(1.0, max(abs(value) for value in eigenvalues))
    minimum = min(eigenvalues)
    if minimum < -_PSD_TOLERANCE * scale:
        raise InputValidationError(
            "covariance_matrix must be positive semidefinite; "
            f"smallest eigenvalue is {minimum:.6g} (tolerance {-_PSD_TOLERANCE * scale:.3g}).",
            hint="A covariance matrix with a negative eigenvalue is not a valid set of variances and covariances.",
            details={"smallest_eigenvalue": minimum},
        )
    return w, sym


def _portfolio_variance(w, cov):
    total = 0.0
    n = len(w)
    for i in range(n):
        for j in range(n):
            total += w[i] * w[j] * cov[i][j]
    if total < 0.0:
        if total > -1e-12:
            return 0.0
        raise UndefinedCalculationError(
            f"Portfolio variance is negative ({total}); check the covariance matrix."
        )
    return total


def portfolio_return(weights, expected_returns):
    """Expected portfolio return."""
    w = _validate_weights(weights)
    returns = as_vector("expected_returns", expected_returns, min_length=1)
    if len(returns) != len(w):
        raise InputValidationError(
            f"expected_returns must have the same length as weights ({len(w)}), got {len(returns)}."
        )
    checked = [require_rate(f"expected_returns[{i}]", value) for i, value in enumerate(returns)]
    value = sum(weight * expected for weight, expected in zip(w, checked))
    return make_result(
        "portfolio_return",
        {"weights": w, "expected_returns": checked},
        {"expected_return": clean_float(value)},
        {"expected_return": "decimal (per period of the return inputs)"},
        _F_PORTFOLIO_RETURN,
        _A_PORTFOLIO_RETURN,
    )


def portfolio_variance(weights, covariance_matrix):
    """Portfolio variance w^T * Sigma * w."""
    w, cov = _validate_covariance(weights, covariance_matrix)
    value = _portfolio_variance(w, cov)
    return make_result(
        "portfolio_variance",
        {"weights": w, "covariance_matrix": cov},
        {"variance": clean_float(value)},
        {"variance": "decimal^2 (variance of returns for the covariance horizon)"},
        _F_PORTFOLIO_VARIANCE,
        _A_PORTFOLIO_VARIANCE,
    )


def portfolio_volatility(weights, covariance_matrix):
    """Portfolio standard deviation."""
    w, cov = _validate_covariance(weights, covariance_matrix)
    variance = _portfolio_variance(w, cov)
    value = math.sqrt(variance)
    return make_result(
        "portfolio_volatility",
        {"weights": w, "covariance_matrix": cov},
        {"volatility": clean_float(value), "variance": clean_float(variance)},
        {
            "volatility": "decimal (standard deviation of returns for the covariance horizon)",
            "variance": "decimal^2 (variance of returns for the covariance horizon)",
        },
        _F_PORTFOLIO_VOLATILITY,
        _A_PORTFOLIO_VOLATILITY,
    )


def beta(asset_returns, market_returns):
    """Beta of an asset from return series."""
    asset = as_vector("asset_returns", asset_returns, min_length=2)
    market = as_vector("market_returns", market_returns, min_length=2)
    if len(asset) != len(market):
        raise InputValidationError(
            f"asset_returns and market_returns must have the same length, got {len(asset)} and {len(market)}."
        )
    n = len(asset)
    mean_asset = sum(asset) / n
    mean_market = sum(market) / n
    market_spread = max(abs(m - mean_market) for m in market)
    if market_spread <= 1e-12 * max(1.0, abs(mean_market)):
        raise UndefinedCalculationError(
            "Beta is undefined: market_returns have zero variance (the market return series is constant).",
            details={"market_variance": 0.0},
        )
    covariance = sum((a - mean_asset) * (m - mean_market) for a, m in zip(asset, market)) / (n - 1)
    market_variance = sum((m - mean_market) ** 2 for m in market) / (n - 1)
    if market_variance <= 0.0:
        raise UndefinedCalculationError(
            "Beta is undefined: market_returns have zero variance (the market return series is constant).",
            details={"market_variance": market_variance},
        )
    value = covariance / market_variance
    return make_result(
        "beta",
        {"asset_returns": asset, "market_returns": market},
        {
            "beta": clean_float(value),
            "covariance": clean_float(covariance),
            "market_variance": clean_float(market_variance),
            "observations": n,
        },
        {
            "beta": "unitless",
            "covariance": "decimal^2 (return covariance)",
            "market_variance": "decimal^2 (return variance)",
            "observations": "count",
        },
        _F_BETA,
        _A_BETA,
    )


def sharpe_ratio(expected_return, risk_free_rate, volatility):
    """Sharpe ratio of a portfolio."""
    rp = require_rate("expected_return", expected_return)
    rf = require_rate("risk_free_rate", risk_free_rate)
    sigma = require_nonnegative("volatility", volatility)
    if sigma == 0.0:
        raise UndefinedCalculationError(
            "Sharpe ratio is undefined when volatility is zero (division by zero).",
            hint="Use a strictly positive volatility; a zero-variance portfolio has no risk-adjusted excess return.",
            details={"volatility": 0.0},
        )
    excess = rp - rf
    value = excess / sigma
    return make_result(
        "sharpe_ratio",
        {"expected_return": rp, "risk_free_rate": rf, "volatility": sigma},
        {"sharpe_ratio": clean_float(value), "excess_return": clean_float(excess)},
        {"sharpe_ratio": "unitless", "excess_return": "decimal (per period of the return inputs)"},
        _F_SHARPE,
        _A_SHARPE,
    )


_WEIGHTS_PARAM = {
    "type": "list[number]",
    "kind": "weight_list",
    "required": True,
    "unit": "decimal fraction",
    "description": "Portfolio weights (must sum to 1; negative weights are short positions).",
}

_COVARIANCE_PARAM = {
    "type": "matrix[number]",
    "kind": "matrix",
    "required": True,
    "unit": "decimal^2 (return covariance)",
    "description": "Symmetric positive semidefinite covariance matrix; row/column order matches weights.",
}

SPECS = {
    "portfolio_return": {
        "name": "portfolio_return",
        "category": "portfolio_and_risk",
        "title": "Expected Portfolio Return",
        "description": "Weighted average of asset expected returns.",
        "formula": _F_PORTFOLIO_RETURN,
        "rate_convention": "Expected returns are decimals for one common horizon; weights are decimal fractions summing to 1.",
        "parameters": {
            "weights": _WEIGHTS_PARAM,
            "expected_returns": {"type": "list[number]", "kind": "rate_list", "required": True, "unit": "decimal (per period)", "description": "Expected return of each asset."},
        },
        "outputs": {"expected_return": {"unit": "decimal (per period of the return inputs)", "description": "Expected portfolio return."}},
        "assumptions": _A_PORTFOLIO_RETURN,
        "primary_output": "expected_return",
    },
    "portfolio_variance": {
        "name": "portfolio_variance",
        "category": "portfolio_and_risk",
        "title": "Portfolio Variance",
        "description": "Portfolio variance from weights and a covariance matrix.",
        "formula": _F_PORTFOLIO_VARIANCE,
        "rate_convention": "Returns and covariances are decimals for one common horizon; covariance matrix must be symmetric positive semidefinite.",
        "parameters": {"weights": _WEIGHTS_PARAM, "covariance_matrix": _COVARIANCE_PARAM},
        "outputs": {"variance": {"unit": "decimal^2 (variance of returns for the covariance horizon)", "description": "Portfolio return variance."}},
        "assumptions": _A_PORTFOLIO_VARIANCE,
        "primary_output": "variance",
    },
    "portfolio_volatility": {
        "name": "portfolio_volatility",
        "category": "portfolio_and_risk",
        "title": "Portfolio Volatility",
        "description": "Portfolio standard deviation from weights and a covariance matrix.",
        "formula": _F_PORTFOLIO_VOLATILITY,
        "rate_convention": "Returns and covariances are decimals for one common horizon; covariance matrix must be symmetric positive semidefinite.",
        "parameters": {"weights": _WEIGHTS_PARAM, "covariance_matrix": _COVARIANCE_PARAM},
        "outputs": {
            "volatility": {"unit": "decimal (standard deviation of returns for the covariance horizon)", "description": "Portfolio return standard deviation."},
            "variance": {"unit": "decimal^2 (variance of returns for the covariance horizon)", "description": "Portfolio return variance."},
        },
        "assumptions": _A_PORTFOLIO_VOLATILITY,
        "primary_output": "volatility",
    },
    "beta": {
        "name": "beta",
        "category": "portfolio_and_risk",
        "title": "Beta",
        "description": "Sensitivity of an asset's returns to market returns.",
        "formula": _F_BETA,
        "rate_convention": "Return series are decimals (not percentage points) for equal periods; beta is unitless.",
        "parameters": {
            "asset_returns": {"type": "list[number]", "kind": "return_series", "required": True, "unit": "decimal (per period)", "description": "Asset returns for n periods (n >= 2)."},
            "market_returns": {"type": "list[number]", "kind": "return_series", "required": True, "unit": "decimal (per period)", "description": "Market returns for the same n periods (n >= 2)."},
        },
        "outputs": {
            "beta": {"unit": "unitless", "description": "Cov(R_a, R_m) / Var(R_m)."},
            "covariance": {"unit": "decimal^2 (return covariance)", "description": "Sample covariance of asset and market returns."},
            "market_variance": {"unit": "decimal^2 (return variance)", "description": "Sample variance of market returns."},
            "observations": {"unit": "count", "description": "Number of paired observations."},
        },
        "assumptions": _A_BETA,
        "primary_output": "beta",
    },
    "sharpe_ratio": {
        "name": "sharpe_ratio",
        "category": "portfolio_and_risk",
        "title": "Sharpe Ratio",
        "description": "Excess return per unit of volatility.",
        "formula": _F_SHARPE,
        "rate_convention": "expected_return, risk_free_rate and volatility are decimals for the same horizon; no annualisation is performed.",
        "parameters": {
            "expected_return": {"type": "number", "kind": "rate", "required": True, "unit": "decimal (per period)", "description": "Expected portfolio return."},
            "risk_free_rate": {"type": "number", "kind": "rate", "required": True, "unit": "decimal (per period)", "description": "Risk-free rate for the same horizon."},
            "volatility": {"type": "number", "kind": "rate", "required": True, "unit": "decimal (per period)", "description": "Portfolio return standard deviation (must be > 0)."},
        },
        "outputs": {
            "sharpe_ratio": {"unit": "unitless", "description": "(E[Rp] - Rf) / sigma_p."},
            "excess_return": {"unit": "decimal (per period of the return inputs)", "description": "E[Rp] - Rf."},
        },
        "assumptions": _A_SHARPE,
        "primary_output": "sharpe_ratio",
    },
}
