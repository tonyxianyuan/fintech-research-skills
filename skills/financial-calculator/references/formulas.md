# Formula Reference

Notation: `r` = nominal annual decimal rate, `m` = compounding / coupon
frequency, `n` = years, `r_p = r / m` = periodic rate, `N = n * m` = number of
periods. All rates are decimals. `--describe <name>` returns the authoritative
machine-readable parameter list.

## Time value of money

### `pv` - Present Value
`PV = FV / (1 + r/m)^(n*m)`
Inputs: `future_value`, `rate`, `years`, optional `compounding_frequency` (1).
Outputs: `present_value`. Domain: `r/m > -1`, `years >= 0`.

### `fv` - Future Value
`FV = PV * (1 + r/m)^(n*m)`
Inputs: `present_value`, `rate`, `years`, optional `compounding_frequency` (1).
Outputs: `future_value`. Domain: `r/m > -1`, `years >= 0`.

### `npv` - Net Present Value
`NPV = sum_{t=0}^{T-1} CF_t / (1 + r/m)^t`, `m = periods_per_year`.
Inputs: `cash_flows` (first at `t = 0`), `rate`, optional `periods_per_year` (1).
Outputs: `npv`, `periodic_discount_rate`, `number_of_periods`.

### `irr` - Internal Rate of Return
Solve `sum_{t=0}^{T-1} CF_t / (1 + r)^t = 0` for periodic `r > -1`.
Inputs: `cash_flows`, optional `periods_per_year` (1), `allow_multiple` (false).
Outputs: `irr_periodic`, `irr_annual_effective = (1 + r)^m - 1`,
`irr_annual_nominal = r * m`, `number_of_roots`, `ambiguous`.
Behaviour: requires at least one positive and one negative cash flow; isolates
all real roots; raises `ambiguous_solution` with all roots if more than one;
raises `undefined_calculation` if none.

### `irr_candidates` - IRR Candidates
Same equation as `irr`; returns every real root without selecting one.
Inputs: `cash_flows`, optional `periods_per_year` (1).
Outputs: `roots_periodic`, `roots_annual_effective`, `roots_annual_nominal`,
`number_of_roots`, `sign_changes`, `ambiguous`.

### `annuity_pv` - Present Value of an Annuity
`PV = PMT * [1 - (1 + r_p)^(-N)] / r_p * (1 + r_p if timing = "begin")`
Inputs: `payment`, `rate`, `years`, optional `compounding_frequency` (1),
`timing` (`"end"` default, `"begin"`). Zero periodic rate: `PV = PMT * N`.
Outputs: `present_value`, `periodic_rate`, `number_of_payments`.

### `annuity_fv` - Future Value of an Annuity
`FV = PMT * [(1 + r_p)^N - 1] / r_p * (1 + r_p if timing = "begin")`
Inputs and outputs as `annuity_pv` with `future_value` as the primary output.

### `annuity_payment` - Annuity Payment
Loan: `PMT = PV / {[1 - (1 + r_p)^(-N)] / r_p * (1 + r_p if begin)}`
Sinking fund: `PMT = FV / {[(1 + r_p)^N - 1] / r_p * (1 + r_p if begin)}`
Inputs: `rate`, `years`, exactly one of `present_value` / `future_value`,
optional `compounding_frequency` (1), `timing` (`"end"`). `years > 0`.
Outputs: `payment`, `periodic_rate`, `number_of_payments`, `annuity_kind`.

### `perpetuity_pv` - Present Value of a Perpetuity
`PV = PMT / r`; first payment at `t = 1`; `r > 0`.
Inputs: `payment`, `rate` (per payment period). Output: `present_value`.

### `growing_perpetuity_pv` - Present Value of a Growing Perpetuity
`PV = PMT / (r - g)`; `PMT` is next period's payment; requires `r > g`, both `> -1`.
Inputs: `payment`, `rate`, `growth_rate`. Output: `present_value`.

### `ear` - Effective Annual Rate
Discrete: `EAR = (1 + r/m)^m - 1`. Continuous: `EAR = e^r - 1`.
Inputs: `nominal_rate`, optional `compounding_frequency` (1), `continuous` (false).
Outputs: `effective_annual_rate`, `periodic_rate` (discrete only).

## Corporate finance

### `capm` - Capital Asset Pricing Model
`Re = Rf + beta * MRP`, where `MRP = Rm - Rf`.
Inputs: `risk_free_rate`, `beta`, `market_risk_premium`. Output: `cost_of_equity`.

### `cost_of_equity` - Cost of Equity
Methods selected by `method`:
- `capm`: `Re = Rf + beta * MRP` (`risk_free_rate`, `beta`, `market_risk_premium`)
- `dividend_growth`: `Re = D1 / P0 + g` (`dividend_per_share`, `price`, `growth_rate`)
- `bond_yield_plus_premium`: `Re = bond_yield + risk_premium`

Outputs: `cost_of_equity`, `method`. Only parameters for the chosen method are
used; missing ones raise `input_validation_error`.

### `after_tax_cost_of_debt` - After-tax Cost of Debt
`After-tax cost of debt = Rd * (1 - t)`
Inputs: `cost_of_debt` (pre-tax), `tax_rate` in `[0, 1]`. Output: `after_tax_cost_of_debt`.

### `wacc` - Weighted Average Cost of Capital
`WACC = (E/V) * Re + (D/V) * Rd * (1 - t)`, `V = E + D`.
Inputs: `equity_value`, `debt_value`, `cost_of_equity`, `cost_of_debt` (pre-tax),
`tax_rate`. `E, D >= 0`, `E + D > 0`.
Outputs: `wacc`, `equity_weight`, `debt_weight`, `after_tax_cost_of_debt`.

## Investment valuation

### `gordon_growth` - Gordon Growth Model
`P0 = D1 / (r - g)`, requires `r > g`.
Inputs: `dividend_next_period`, `required_return`, `growth_rate`. Output: `value_per_share`.

### `terminal_value` - Terminal Value
- `method="gordon"`: `TV_n = CF_n * (1 + g) / (r - g)` (`last_cash_flow`,
  `discount_rate`, `growth_rate`)
- `method="exit_multiple"`: `TV_n = metric * exit_multiple` (`exit_multiple > 0`,
  `metric`, `last_cash_flow` echoed)

Outputs: `terminal_value`, and `next_period_cash_flow` for Gordon. The value is
at `t = n` and is not discounted.

### `dcf` - Discounted Cash Flow
`EV = sum_{t=1}^{n} FCF_t / (1 + r)^t + TV_n / (1 + r)^n`
`Equity = EV - net_debt`; `value_per_share = Equity / shares_outstanding`.
Inputs: `free_cash_flows`, `discount_rate`, exactly one terminal method:
`terminal_growth_rate` or (`exit_multiple` and `terminal_metric`); optional
`net_debt` (0), `shares_outstanding`.
Outputs: `pv_explicit_cash_flows`, `terminal_value`, `pv_terminal_value`,
`enterprise_value`, `equity_value`, `terminal_method`, and `value_per_share`
when shares are supplied.

### `ddm` - Dividend Discount Model
`P0 = sum_{t=1}^{n} D_t / (1 + r)^t + [D_n * (1 + g) / (r - g)] / (1 + r)^n`
Inputs: `dividends` (non-negative, `t = 1..n`), `required_return`,
`terminal_growth_rate`; requires `r > g`.
Outputs: `value_per_share`, `pv_explicit_dividends`, `terminal_value`,
`pv_terminal_value`.

## Bond valuation

All bond functions share the parameter set `face_value`, `coupon_rate`, `ytm`,
`years_to_maturity`, optional `coupons_per_year` (1). Pricing is on a coupon
date: `N = years * m` must be a positive integer; `y = ytm / m > -1`;
periodic coupon `C = face_value * coupon_rate / m`.

### `bond_price` - Bond Price
`P = sum_{t=1}^{N} C / (1 + y)^t + F / (1 + y)^N`
Outputs: `price`, `clean_price`, `dirty_price`, `accrued_interest` (0),
`coupon_payment`, `annual_coupon`, `periodic_yield`, `number_of_periods`.

### `bond_ytm` - Yield to Maturity
Solve the price equation for `y`, then `ytm = y * m`; also
`ytm_annual_effective = (1 + y)^m - 1`. Price is strictly decreasing in `y`
for positive cash flows, so the root is unique (bracketing + bisection).
Inputs: `price` (clean price on a coupon date), `face_value`, `coupon_rate`,
`years_to_maturity`, optional `coupons_per_year`.
Outputs: `ytm`, `ytm_annual_effective`, `periodic_yield`, `coupon_payment`,
`number_of_periods`.

### `current_yield` - Current Yield
`Current yield = (face_value * coupon_rate) / price`
Inputs: `face_value`, `coupon_rate`, `price`. Outputs: `current_yield`, `annual_coupon`.

### `macaulay_duration` - Macaulay Duration
`D_mac(periods) = sum t * PV(CF_t) / P`; `D_mac(years) = D_mac(periods) / m`.
Outputs: `macaulay_duration_years`, `macaulay_duration_periods`, `price`.

### `modified_duration` - Modified Duration
`D_mod = D_mac(years) / (1 + y)`.
Outputs: `modified_duration_years`, `macaulay_duration_years`, `price`.

### `convexity` - Convexity
`C = [sum t * (t + 1) * CF_t / (1 + y)^(t + 2)] / P / m^2` (annualised).
Outputs: `convexity`, `modified_duration_years`, `price`.
Price-change approximation: `dP/P ~ -D_mod * dy + 0.5 * C * dy^2`.

Not in scope: date-based settlement, accrued interest between coupon dates,
day-count conventions and fractional coupon periods.

## Financial ratios

Each ratio returns `{"value": decimal}` with unit `ratio (decimal)`. See
`ratio-definitions.md` for the full table. `financial_ratios` takes an `inputs`
object and returns `computed`, `skipped`, `computed_count`, `skipped_count`.

## Portfolio and risk

### `portfolio_return` - Expected Portfolio Return
`E[Rp] = sum_i w_i * E[R_i]`; weights sum to 1.
Inputs: `weights`, `expected_returns`. Output: `expected_return`.

### `portfolio_variance` - Portfolio Variance
`Var(Rp) = w^T * Sigma * w`.
Inputs: `weights` (sum to 1), `covariance_matrix` (symmetric PSD; singular
allowed). Output: `variance`.

### `portfolio_volatility` - Portfolio Volatility
`sigma_p = sqrt(w^T * Sigma * w)`. Inputs as `portfolio_variance`.
Outputs: `volatility`, `variance` (0 when the portfolio is risk-free).

### `beta` - Beta
`beta = Cov(R_a, R_m) / Var(R_m)` using `n - 1` degrees of freedom.
Inputs: `asset_returns`, `market_returns` (equal length `n >= 2`; decimal
return series). Requires positive market variance.
Outputs: `beta`, `covariance`, `market_variance`, `observations`.

### `sharpe_ratio` - Sharpe Ratio
`Sharpe = (E[Rp] - Rf) / sigma_p`; requires `sigma_p > 0`.
Inputs: `expected_return`, `risk_free_rate`, `volatility` (same horizon).
Outputs: `sharpe_ratio`, `excess_return`.
