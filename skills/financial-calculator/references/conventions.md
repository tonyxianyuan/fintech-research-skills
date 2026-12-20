# Conventions and Assumptions

This document defines the numerical conventions used by every calculation in
the Financial Calculator Skill. Each calculation's `assumptions` field repeats
the subset that applies to it.

## 1. Decimal rates and explicit percentage conversion

- All rates are decimals: 8% is `0.08`, 0.5% is `0.005`, 150% is `1.5`.
- Results report rates as decimals with units such as `decimal (effective annual)`.
  The assistant may display them as percentages when explaining, but inputs and
  outputs of the calculator are decimals.
- The calculator never guesses whether an input is a percentage. `rate = 8`
  in decimal mode is an 800% rate.
- Percentage-to-decimal conversion happens only when explicitly requested:
  - Python: `Calculator.calculate(name, inputs, rate_unit="percent")` or
    `inputs["rate_unit"] = "percent"`, or call `percent_to_decimal(value)`.
  - CLI: `--rate-unit percent` or `"rate_unit": "percent"` in the request JSON.
- Only parameters whose registry metadata has `kind: "rate"` (or
  `kind: "rate_list"`) are converted. Amounts, periods, weights, fractions such
  as `tax_rate`, and return series for `beta` are never converted.

## 2. Per-model rate validation

Rates are not rejected for being large. Each model enforces only its own
domain:

| Model | Domain enforced |
|---|---|
| `pv`, `fv`, annuities | periodic rate `rate / m > -1` |
| `npv` | periodic discount rate `rate / periods_per_year > -1` |
| `irr`, `irr_candidates` | real roots with `r > -1` |
| `perpetuity_pv` | `rate > 0` |
| `growing_perpetuity_pv` | `rate > growth_rate`, both `> -1` |
| `ear` | `nominal_rate / m > -1` (discrete) |
| `capm`, `cost_of_equity`, `after_tax_cost_of_debt`, `wacc` | rates `> -1`; `tax_rate` in `[0, 1]` |
| `gordon_growth`, `terminal_value` (Gordon), `dcf` (Gordon), `ddm` | `discount_rate > growth_rate`, both `> -1` |
| `bond_*` | periodic yield `ytm / m > -1` |
| `sharpe_ratio` | returns `> -1`, `volatility > 0` |

A rate of `1.5` (150%) is accepted wherever the formula is defined.

## 3. Annual versus periodic rates

Every rate parameter has a documented quoting convention in the registry:

- `rate`, `nominal_rate`, `discount_rate`, `required_return`, `ytm`,
  `coupon_rate`, `cost_of_equity`, `cost_of_debt`, `risk_free_rate` are nominal
  annual decimals unless the parameter description says "per period".
- `perpetuity_pv` and `growing_perpetuity_pv` take a rate **per payment
  period**. For monthly payments, divide the annual rate by 12 before calling.
- Frequency parameters convert a nominal annual rate into a periodic rate:

  | Parameter | Used by | Periodic rate |
  |---|---|---|
  | `compounding_frequency` (m) | `pv`, `fv`, `annuity_*`, `ear` | `rate / m` |
  | `periods_per_year` (m) | `npv`, `irr`, `irr_candidates` | `rate / m` |
  | `coupons_per_year` (m) | `bond_*` | `ytm / m`, coupon `face * coupon_rate / m` |

- When the frequency is 1, the nominal annual rate equals the effective annual
  rate.
- The number of periods is `years * m`. `pv`/`fv` accept fractional years;
  annuities require `years > 0`; bonds require `years * coupons_per_year` to be
  a positive integer.

## 4. Nominal versus effective annualisation

- **Effective annual rate**: `(1 + periodic_rate)^m - 1`. This is what `ear`
  returns, and what `irr_annual_effective` and `ytm_annual_effective` report.
- **Nominal annual rate**: `periodic_rate * m` (simple multiplication, no
  compounding). This is the bond-market convention for `ytm` and is reported by
  `irr_annual_nominal`.
- CAPM, WACC, DDM, Gordon growth and DCF use effective annual decimals with no
  intra-year compounding.

## 5. Cash-flow timing

- `npv`, `irr`, `irr_candidates`: cash flows are equally spaced, one per period,
  with `CF_0` at `t = 0` and later flows at the end of periods `1..T-1`.
- `annuity_pv`, `annuity_fv`, `annuity_payment`: `timing="end"` is an ordinary
  annuity (payments at period end); `timing="begin"` is an annuity due
  (payments at period start). The number of payments is `years * m`.
- `perpetuity_pv`, `growing_perpetuity_pv`, `gordon_growth`, `ddm`: the first
  payment/dividend occurs one period ahead (`t = 1`).
- `dcf`: free cash flows occur at `t = 1..n`; the terminal value is measured at
  `t = n` and discounted `n` periods. No mid-year convention by default.
- `dcf` and `ddm` with `mid_year_convention=true`: explicit flows are discounted
  at exponents `t - 0.5` and the terminal value at `n - 0.5` (every flow,
  including the terminal value, is shifted half a period earlier).
- Bonds (coupon-date model): the next coupon is exactly one coupon period away
  and an integer number of coupon periods remains.
- Bonds (settlement-date model): time to each remaining cash flow is `t_k =
  k - f` coupon periods from `settlement_date`, where `f` is the day-count
  fraction of the current coupon period elapsed and `k = 1` is the next coupon.

## 6. Currency and external data

- The calculator performs no currency conversion and attaches no currency code.
  All monetary inputs must be in one consistent currency.
- Results label monetary outputs as `currency`, `currency per period`,
  `currency per share` or `currency per year`.
- `dcf` subtracts `net_debt` (total debt minus cash; negative for net cash) from
  enterprise value to obtain equity value and divides by `shares_outstanding`
  when supplied.
- The calculator does not retrieve market data. An assistant using the Skill
  must obtain prices, yields, statements and exchange rates from its own data
  source or the user, record source dates and currencies, and perform any
  currency conversion explicitly before calling the calculator.

## 7. IRR, conditioning and MIRR

- IRR is defined as a real rate `r > -1` solving
  `sum CF_t / (1 + r)^t = 0`. With `x = 1/(1 + r) > 0` this is
  `P(x) = sum CF_t x^t = 0`.
- **Conventional cash flows (one sign change).** Descartes' rule of signs gives
  at most one positive root. The root is bracketed directly in r-space (sign at
  `r -> +inf` is the lowest coefficient; sign at `r -> -1+` is the leading
  coefficient) and found by bisection to floating-point resolution. Each sign
  evaluation is `O(periods)` and overflow-safe (for `r >= 0` evaluate `P` at
  `x <= 1`; for `-1 < r < 0` evaluate the reversed polynomial at `y = 1 + r`).
  There is no period-count limit on this path.
- **Non-conventional cash flows (more than one sign change).** All positive
  roots of `P` are isolated with Rolle's-theorem recursion on the derivative
  (this also recovers even-multiplicity roots), then each root is refined by
  bisection in r-space. Root isolation cost grows with the degree, so degrees
  above 400 are rejected with a `calculation_error` that recommends `mirr`
  (or aggregating cash flows).
- If no root exists, `irr` raises `undefined_calculation`.
- If more than one root exists, `irr` raises `ambiguous_solution` with every
  root and condition number in `details`; it never returns one root as the
  unique answer. `irr(..., allow_multiple=True)` and `irr_candidates` return all
  roots with `ambiguous: true`.
- **Conditioning.** Each root is reported with a dimensionless sensitivity
  indicator `|dNPV/dr| * |1+r| / sum(|CF_t| x^t)`. Values below `1e-6` set
  `ill_conditioned: true`; this happens at roots of even multiplicity and at
  very close root pairs. Such roots are mathematically valid but change
  strongly under tiny cash-flow perturbations, so explain that sensitivity and
  consider `mirr`. Simple, well-separated roots have indicators of order 0.1-1.
- **MIRR (`mirr`).** `MIRR = (FV_positive / -PV_negative)^(1/n) - 1` with
  `FV_positive = sum_{CF_t > 0} CF_t (1 + rr)^(n - t)`,
  `PV_negative = sum_{CF_t < 0} CF_t / (1 + rf)^t`, `n = periods - 1`, and
  `rf`, `rr` the periodic finance and reinvestment rates
  (`finance_rate / periods_per_year`, `reinvestment_rate / periods_per_year`).
  It requires at least one positive and one negative cash flow and yields a
  unique result, resolving the multiple-IRR ambiguity. Annualisation is
  reported as effective `(1 + mirr)^m - 1` and nominal `mirr * m`.

## 8. Bond models

### 8.1 Coupon-date model (`bond_price`, `bond_ytm`, durations, `current_yield`)

- Coupons `coupons_per_year` times per year, periodic coupon
  `face * coupon_rate / m`, periodic yield `ytm / m`.
- Integer number of remaining coupon periods; `accrued_interest = 0`,
  `clean_price = dirty_price = price`.
- `bond_ytm` uses bracketing plus bisection on the strictly decreasing price
  function; for positive cash flows the root is unique.
- Macaulay duration is reported in periods and years; modified duration is
  `D_mac(years) / (1 + y)`; convexity is annualised by dividing by `m^2`.
- Semiannual coupon bonds with `ytm = 6%` have `ytm_annual_effective = 6.09%`.

### 8.2 Settlement-date model (`*_on_date`, `accrued_interest`)

- **Coupon schedule.** Generated backwards from `maturity_date` in steps of
  `12 / m` months; `m = coupons_per_year` must be one of 1, 2, 3, 4, 6, 12.
  If `maturity_date` is the last calendar day of its month, every coupon date
  is the last day of its month (for example 31 Aug -> 28/29 Feb); otherwise the
  maturity day of month is clipped to each target month.
- **Settlement.** `settlement_date < maturity_date`. If settlement is a coupon
  date, `last_coupon_date = settlement_date`, accrued interest is zero and the
  next coupon is one period later. Otherwise the last coupon is the most recent
  scheduled date on or before settlement.
- **Day-count fraction `f`** of the current coupon period elapsed:
  - `actual/actual` (default, ICMA): actual days from last coupon to settlement
    divided by actual days in the current coupon period.
  - `30/360` (US, SIFMA bond basis): adjusted 30/360 days divided by `360 / m`.
    Rules: last-day-of-February starts are treated as day 30; if both dates are
    last days of February the end is day 30; an end day of 31 becomes 30 when
    the start day is 30 or 31; a start day of 31 becomes 30.
  - `actual/365`: actual days elapsed divided by `365 / m`.
  - `actual/360`: actual days elapsed divided by `360 / m`.
- **Accrued interest** `= coupon_payment * f` with
  `coupon_payment = face * coupon_rate / m`.
- **Pricing.** `dirty_price = sum_{k=1}^{N} CF_k / (1 + y)^(k - f)` with
  `y = ytm / m`; `clean_price = dirty_price - accrued_interest`. Fractional
  periods therefore use compound exponents (true yield), not simple interest.
- **Yield.** `bond_ytm_on_date` solves the dirty-price equation for `y` by
  bracketing and bisection; reports nominal `ytm = y * m`, effective
  `(1 + y)^m - 1`, `periodic_yield`, `dirty_price` and `accrued_interest`.
- **Analytics.** Time exponents are `t_k = k - f`. Macaulay duration in periods
  is `sum t_k PV(CF_k) / dirty`, in years divided by `m`; modified duration is
  Macaulay years `/(1 + y)`; annualised convexity is
  `[sum t_k (t_k + 1) CF_k / (1 + y)^(t_k + 2)] / dirty / m^2`.
- On a coupon date these functions reduce to the coupon-date model.
- Not modelled: default, credit spreads, embedded options, ex-dividend periods,
  business-day adjustment, settlement lag (T+1/T+2) and other 30/360 variants
  (30E/360, ISDA actual/actual).

## 9. Portfolio mathematics

- Weights must sum to 1 within `1e-6`; negative weights represent short
  positions.
- `covariance_matrix` must be square, symmetric within tolerance and positive
  semidefinite: its smallest eigenvalue must be `>= -1e-8 * scale` (computed
  with cyclic Jacobi rotations). Positive **semi**definiteness is sufficient,
  so singular covariance matrices (perfect correlation, redundant assets,
  risk-free assets with zero variance rows) are valid.
- Portfolio variance is `w^T Sigma w`; a tiny negative value from rounding is
  clamped to 0, a materially negative value raises an error.
- Zero-variance portfolios return volatility `0.0`. `sharpe_ratio` requires
  `volatility > 0` and raises `undefined_calculation` otherwise.
- `beta` uses sample covariance and variance with `n - 1` degrees of freedom;
  the ratio is unchanged if both use `n`. A constant market series (zero
  variance) raises `undefined_calculation`.
- Return inputs are decimals for one common horizon; no annualisation is
  performed inside `portfolio_*`, `beta` or `sharpe_ratio`.

## 10. Financial ratios

- All ratios are decimal fractions: `0.40` means 40%.
- Denominators that must be economically positive are validated: revenue,
  total assets, shareholders' equity, current liabilities, interest expense,
  EPS, book value per share, sales per share, price per share, EBITDA,
  positive growth for PEG. Zero or negative values raise
  `input_validation_error`.
- `financial_ratios` computes only ratios whose required inputs are present
  and valid; the rest are listed under `skipped` with a reason. Missing inputs
  are never defaulted or invented.
- `peg_ratio` divides P/E by `earnings_growth_rate * 100` so growth is measured
  in percentage points while the input remains a decimal.
- Inside the `financial_ratios` batch object, `earnings_growth_rate` is declared
  in the registry as the object's only rate key: with `rate_unit="percent"` it
  is divided by 100 like any other rate parameter, while amounts and the
  `pe_ratio` multiple are not converted. In decimal mode it is used as given.
- `financial_ratios` may reuse the `pe_ratio` it computed from
  `price_per_share` and `earnings_per_share` as an input to `peg_ratio`; this is
  the only derived input in the batch calculation.

## 11. Error model and result envelope

- Envelope keys: `calculation`, `inputs`, `result`, `units`, `formula`,
  `assumptions`. `inputs` echoes the normalised inputs used and adds
  `rate_unit_applied`.
- Errors are typed: `input_validation_error`, `undefined_calculation`,
  `convergence_error`, `ambiguous_solution`. Each carries a message, optional
  hint and optional details (missing parameters, allowed parameters, roots,
  eigenvalues).
- Inputs must be finite JSON numbers (not booleans or numeric strings). `NaN`
  and infinity are rejected. Overflow during exponentiation raises a
  `calculation_error` instead of returning `inf`.
