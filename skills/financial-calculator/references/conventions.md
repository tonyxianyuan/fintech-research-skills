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
  `t = n` and discounted `n` periods. No mid-year convention.
- Bonds: the next coupon is exactly one coupon period away and an integer number
  of coupon periods remains.

## 6. Currency

- The calculator performs no currency conversion and attaches no currency code.
  All monetary inputs must be in one consistent currency.
- Results label monetary outputs as `currency`, `currency per period` or
  `currency per share`.
- `dcf` subtracts `net_debt` (total debt minus cash; negative for net cash) from
  enterprise value to obtain equity value and divides by `shares_outstanding`
  when supplied.

## 7. IRR and non-conventional cash flows

- IRR is defined as a real rate `r > -1` solving
  `sum CF_t / (1 + r)^t = 0`.
- The solver substitutes `x = 1/(1 + r) > 0`, turning the equation into a
  polynomial `P(x) = sum CF_t x^t`. All positive real roots of `P` are isolated
  by Rolle's-theorem recursion on the derivative plus bisection, including
  roots of even multiplicity.
- Conventional cash flows (one sign change) have at most one real IRR.
- Non-conventional cash flows (more than one sign change) may have several
  real IRRs or none. By Descartes' rule of signs the number of positive roots
  is at most the number of sign changes (less an even number).
- If no root exists, `irr` raises `undefined_calculation`.
- If more than one root exists, `irr` raises `ambiguous_solution` with every
  root in `details`; it never returns one root as the unique answer.
  `irr(..., allow_multiple=True)` and `irr_candidates` return all roots with
  `ambiguous: true`.
- A single root with non-conventional cash flows is returned but flagged in
  `assumptions`.
- Limitation: roots that are extremely close together (near-multiple roots) are
  numerically ill-conditioned; roots are approximate within solver tolerance
  (bisection to roughly machine precision on the polynomial).

## 8. Bond model scope

Implemented (standard fixed-coupon bond, priced on a coupon date):

- Coupons `coupons_per_year` times per year, periodic coupon
  `face * coupon_rate / m`, periodic yield `ytm / m`.
- Integer number of remaining coupon periods; `accrued_interest = 0`,
  `clean_price = dirty_price = price`.
- `bond_ytm` uses bracketing plus bisection on the strictly decreasing price
  function; for positive cash flows the root is unique.
- Macaulay duration is reported in periods and years; modified duration is
  `D_mac(years) / (1 + y)`; convexity is annualised by dividing by `m^2`.
- Semiannual coupon bonds with `ytm = 6%` have `ytm_annual_effective = 6.09%`.

Not implemented (separate extension):

- Settlement dates between coupon dates, accrued interest, clean versus dirty
  price away from a coupon date, day-count conventions (30/360, actual/actual,
  actual/365), ex-dividend dates and fractional coupon periods.
- These are deliberately rejected (`years * coupons_per_year` must be an
  integer) rather than approximated without defined conventions.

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
- Inside the `financial_ratios` batch object, `earnings_growth_rate` is always a
  decimal fraction, including when `rate_unit="percent"` is used: the batch
  `inputs` object is not transformed because it mixes rates with amounts and
  ratio multiples.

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
