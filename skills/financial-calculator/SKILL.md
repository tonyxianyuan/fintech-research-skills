---
name: financial-calculator
description: Performs accurate, auditable financial calculations using Python and the standard library only. Use when the user asks to compute or explain present value, future value, NPV, IRR, MIRR, annuities, perpetuities, effective annual rate, CAPM, cost of equity, cost of debt, WACC, DCF with year-end or mid-year convention, DDM, Gordon growth, terminal value, bond price, yield to maturity, current yield, duration, convexity, accrued interest, clean and dirty bond prices with settlement dates and day-count conventions (actual/actual, 30/360, actual/365, actual/360), profitability, liquidity, leverage or market valuation ratios, expected portfolio return, portfolio variance or volatility, beta, or Sharpe ratio; or asks to value a bond, stock, project or portfolio from explicit inputs.
---

# Financial Calculator

## What this skill does

Turns a financial calculation request into a validated Python calculation and an
auditable result. Python performs every numerical step; the assistant interprets
the request, selects the calculation, supplies explicit inputs, runs the script
and explains the output. No calculation code contains LLM logic.

The Skill is self-contained under `skills/financial-calculator/`:

- `scripts/financial_calculator/` - importable Python package (standard library only)
- `scripts/calculate.py` - JSON-in / JSON-out command-line entry point
- `references/` - conventions, formulas and ratio definitions

## When to use this skill

Use it when the request is a numerical finance calculation with explicit or
obtainable inputs, for example:

- "What is the present value of 1,000 received in 5 years at 8%?"
- "Compute the NPV and IRR of cash flows -100, 60, 60 at 10%."
- "What is the WACC with 60% equity at 12% and 40% debt at 8%, tax 30%?"
- "Value a stock with next dividend 3, required return 10%, growth 5%."
- "Price a 5-year 8% annual coupon bond at a 6% yield."
- "Price a 6% semiannual bond settled on 2026-07-01 that matures 2030-10-01; show accrued interest."
- "Compute accrued interest for a bond settled between coupon dates under 30/360."
- "What is the MIRR if outflows are financed at 10% and inflows are reinvested at 12%?"
- "Value the same DCF assuming cash flows arrive mid-year."
- "Calculate ROE, current ratio and P/E from these figures."
- "What is the Sharpe ratio for a 12% return, 3% risk-free rate, 18% volatility?"

Do **not** use it for data retrieval, currency conversion, tax advice,
accounting standard interpretation or forecasting that requires information
the user has not supplied. Missing inputs must be requested from the user,
never invented.

## Live data and missing inputs

The calculator has no market-data access and never fabricates data. When a
request needs inputs that are not in the conversation (prices, yields, share
counts, financial statements, exchange rates, live rates), the assistant must:

- retrieve the values through its own data source or connector, and state the
  source date and currency of each value; or ask the user to provide them;
- convert any foreign-currency amount to one consistent currency with an
  explicit exchange rate before calling the calculator, and record that rate
  as an assumption in the explanation;
- never substitute a remembered, estimated or placeholder value silently.

If the required inputs cannot be obtained, say so instead of running the
calculation with invented numbers.

## Workflow

1. **Interpret the request.** Identify the quantity, the inputs, the currency
   (all amounts must share one currency) and the time unit of the cash flows.
2. **Select the calculation.** Find the name in the catalog below. Use
   `--list` or `--describe <name>` to confirm required and optional parameters,
   units and rate conventions before calling.
3. **Resolve units explicitly.** Rates are decimals (`8% = 0.08`). If the user
   expresses rates as percentages, either convert them yourself
   (`percent_to_decimal`) or pass `rate_unit="percent"` / `--rate-unit percent`.
   Never pass a percentage where a decimal is expected and never let the tool
   guess: a rate of `8` in decimal mode means 800%.
4. **Execute the calculation.** Prefer the CLI for one-off requests and the
   Python API when composing several calculations.
5. **Explain the result.** Report the primary output with its unit, show the
   formula and state the relevant assumptions and limitations. In prose you may
   write rates as percentages, but keep clear that inputs were decimals.

## Running calculations

### Command line (JSON in, JSON out)

```bash
# Discover calculations
python skills/financial-calculator/scripts/calculate.py --list
python skills/financial-calculator/scripts/calculate.py --list --json --category bond_valuation
python skills/financial-calculator/scripts/calculate.py --describe npv

# Execute a request
python skills/financial-calculator/scripts/calculate.py \
  --input '{"calculation": "npv", "inputs": {"cash_flows": [-100, 60, 60], "rate": 0.10}}'

# Explicit percentage conversion (rate 8 means 8%)
python skills/financial-calculator/scripts/calculate.py \
  --input '{"calculation": "pv", "inputs": {"future_value": 1000, "rate": 8, "years": 5}, "rate_unit": "percent"}'
```

Success prints `{"ok": true, ...envelope}` with exit code 0. A calculation or
validation error prints `{"ok": false, "error": {...}}` with exit code 1; a
malformed request exits with code 2.

### Python API

```python
from financial_calculator import Calculator, npv, irr

# Unified interface (accepts JSON-compatible dicts)
envelope = Calculator.calculate("npv", {"cash_flows": [-100, 60, 60], "rate": 0.10})
value = Calculator.value("npv", {"cash_flows": [-100, 60, 60], "rate": 0.10})

# Direct module functions
result = npv([-100, 60, 60], 0.10)["result"]["npv"]
```

Other Skills can import `financial_calculator` directly and inspect
`describe_calculation(name)` / `list_specs()` for machine-readable metadata.

## Calculation catalog

### Time value of money

| Name | Use when the user asks for |
|---|---|
| `pv` | Present value of a single future amount |
| `fv` | Future value of a single present amount |
| `npv` | Net present value of equally spaced cash flows |
| `irr` | Internal rate of return of a cash-flow stream |
| `irr_candidates` | Every real IRR, to inspect ambiguous cash flows |
| `mirr` | Modified IRR: unique rate with explicit finance and reinvestment rates |
| `annuity_pv` | Present value of a level annuity (ordinary or due) |
| `annuity_fv` | Future value of a level annuity (ordinary or due) |
| `annuity_payment` | Loan payment or sinking-fund deposit |
| `perpetuity_pv` | Present value of a level perpetuity |
| `growing_perpetuity_pv` | Present value of a growing perpetuity |
| `ear` | Effective annual rate from a nominal annual rate |

### Corporate finance

| Name | Use when the user asks for |
|---|---|
| `capm` | Cost of equity from risk-free rate, beta and market risk premium |
| `cost_of_equity` | Cost of equity via CAPM, dividend growth or bond yield plus premium |
| `after_tax_cost_of_debt` | Pre-tax debt cost adjusted for tax |
| `wacc` | Weighted average cost of capital |

### Investment valuation

| Name | Use when the user asks for |
|---|---|
| `gordon_growth` | Constant-growth dividend valuation |
| `terminal_value` | Terminal value by Gordon growth or exit multiple |
| `dcf` | Enterprise / equity value from free cash flows and a terminal value |
| `ddm` | Multi-stage dividend discount model value per share |

### Bond valuation - coupon-date model (integer periods)

| Name | Use when the user asks for |
|---|---|
| `bond_price` | Bond price from coupon rate, face value, maturity and yield |
| `bond_ytm` | Yield to maturity from price |
| `current_yield` | Annual coupon divided by price |
| `macaulay_duration` | PV-weighted average time to cash flows |
| `modified_duration` | Price sensitivity to yield changes |
| `convexity` | Second-order price sensitivity |

### Bond valuation - settlement-date model (fractional periods, accrued interest)

| Name | Use when the user asks for |
|---|---|
| `accrued_interest` | Accrued interest between coupon dates under a day-count convention |
| `bond_price_on_date` | Clean and dirty price for settlement between coupon dates |
| `bond_ytm_on_date` | Yield to maturity from a clean price at settlement |
| `macaulay_duration_on_date` | Macaulay duration with fractional periods from settlement |
| `modified_duration_on_date` | Modified duration with fractional periods from settlement |
| `convexity_on_date` | Annualised convexity with fractional periods from settlement |

Use the settlement-date functions whenever the user gives calendar dates
(`settlement_date`, `maturity_date`) or asks for accrued interest, clean/dirty
price or a day-count convention. Use the coupon-date functions only when the
bond is priced exactly on a coupon date with an integer number of periods left.

### Financial ratios

| Name | Use when the user asks for |
|---|---|
| `gross_margin`, `operating_margin`, `net_margin` | Profitability margins |
| `roa`, `roe` | Return on assets / equity |
| `current_ratio`, `quick_ratio`, `cash_ratio` | Liquidity |
| `debt_to_equity`, `debt_to_assets`, `equity_multiplier`, `interest_coverage` | Leverage |
| `pe_ratio`, `pb_ratio`, `ps_ratio`, `dividend_yield`, `ev_ebitda`, `peg_ratio` | Market valuation |
| `financial_ratios` | Batch: compute every ratio whose inputs are present |

### Portfolio and risk

| Name | Use when the user asks for |
|---|---|
| `portfolio_return` | Expected portfolio return from weights and expected returns |
| `portfolio_variance` | Portfolio variance from weights and a covariance matrix |
| `portfolio_volatility` | Portfolio standard deviation |
| `beta` | Beta from asset and market return series |
| `sharpe_ratio` | Excess return per unit of volatility |

## Conventions that must be respected

- **Rates are decimals.** `8% = 0.08`. Percentage-to-decimal conversion only
  happens when explicitly requested (`rate_unit="percent"` / `--rate-unit percent`
  or `percent_to_decimal`). The tool never guesses.
- **Rates >= 1 are not rejected automatically.** Each model validates only its
  own domain (for example `rate > -1` per period, `rate > growth_rate` for
  perpetuities, `rate > 0` for a level perpetuity). A rate of `1.5` is a valid
  150% rate where the formula is defined.
- **Nominal versus effective rates are explicit.** `rate` / `ytm` / `coupon_rate`
  are nominal annual decimals converted to periodic rates with the stated
  frequency (`compounding_frequency`, `periods_per_year`, `coupons_per_year`).
  When the frequency is 1, nominal annual equals effective annual. IRR and YTM
  report both nominal and effective annualisations.
- **Discount rates match cash-flow periods.** For `npv` and `irr`, cash flows are
  one per period with `CF_0` at `t = 0`; the periodic rate is
  `rate / periods_per_year`.
- **Currency is not converted.** All monetary inputs must be in one currency.
- **IRR is never assumed unique.** Non-conventional cash flows may have several
  real IRRs or none. `irr` raises `ambiguous_solution` with every root when more
  than one exists; `irr(..., allow_multiple=True)` or `irr_candidates` returns
  all roots explicitly flagged. Never present one root as the unique IRR.
  Conventional cash flows use a direct bracket + bisection in rate space
  (linear in the number of periods, no degree limit). Non-conventional cash
  flows are solved by polynomial root isolation up to 400 periods; beyond that
  the calculation is rejected explicitly and `mirr` should be used.
- **IRR conditioning is reported.** Every root carries a sensitivity indicator
  (dimensionless `|dNPV/dr| * |1+r| / sum(|CF_t| x^t)`); `ill_conditioned` is
  true when it is below `1e-6`, which flags near-multiple roots that are highly
  sensitive to small cash-flow changes. Recommend `mirr` for non-conventional
  cash flows, conflicting signs or ill-conditioned roots.
- **MIRR is unique.** `mirr` requires explicit `finance_rate` (on negative
  cash flows) and `reinvestment_rate` (on positive cash flows) and both positive
  and negative cash flows; it has exactly one value for any such stream.
- **Bond model selection.** Settlement-date functions (`*_on_date`,
  `accrued_interest`) price fixed-coupon bonds between coupon dates, with
  `coupons_per_year` in {1,2,3,4,6,12}, a schedule generated backwards from
  `maturity_date` (end-of-month preserved), accrued interest = coupon * fraction
  and compound fractional-period discounting. `day_count` is explicit:
  `actual/actual` (ICMA, default), `30/360` (US SIFMA), `actual/365`,
  `actual/360`. The coupon-date functions (`bond_price`, `bond_ytm`, durations)
  remain for integer remaining periods on a coupon date (accrued interest zero).
- **DCF and DDM timing.** Default is end-of-year cash flows. Set
  `mid_year_convention=true` to discount explicit flows at `t - 0.5` and the
  terminal value at `n - 0.5`; say clearly in the explanation which convention
  was used.
- **Covariance matrices** must be symmetric positive semidefinite; singular
  PSD matrices are valid. Zero-variance portfolios return zero volatility and
  an explicitly undefined Sharpe ratio.
- **Missing data is never invented.** Ratios and calculations fail or report
  `skipped` with a reason; they never substitute zero or an assumed value.

Full details: `references/conventions.md`.

## Input validation requirements

- Every parameter is checked for presence, type and finiteness. Booleans,
  strings such as `"8%"`, `NaN` and infinities are rejected.
- Unknown parameter names are rejected with the list of allowed parameters.
- Required parameters that are missing or `null` are reported together.
- Model-specific domains are enforced: positive face values, non-negative
  coupons, integer coupon periods, weights summing to 1, symmetric PSD
  covariance matrices, `required_return > growth_rate`, non-zero denominators
  for ratios, positive market variance for beta, positive volatility for the
  Sharpe ratio.
- Settlement-date bond parameters are validated: ISO `YYYY-MM-DD` dates,
  `settlement_date < maturity_date`, `coupons_per_year` dividing 12, and
  `day_count` one of `actual/actual`, `30/360`, `actual/365`, `actual/360`.
- Boolean flags (`mid_year_convention`, `allow_multiple`, `continuous`) must be
  JSON booleans, not strings or numbers.
- A `rate_unit` other than `decimal` or `percent` is rejected.

## Output contract

Every successful calculation returns one JSON object with exactly these keys:

| Key | Meaning |
|---|---|
| `calculation` | Calculation name |
| `inputs` | Normalised inputs actually used (including `rate_unit_applied`) |
| `result` | Object of named outputs (scalars, lists or nested objects) |
| `units` | Unit string for every key in `result` |
| `formula` | Formula or method used |
| `assumptions` | List of assumptions, conventions and limitations |

Errors are raised as typed exceptions and, in the CLI, returned as
`{"ok": false, "error": {"type", "message", "hint"?, "details"?}}`.

## Error handling instructions

| Error type | Meaning | What to do |
|---|---|---|
| `input_validation_error` | Missing/unknown parameter, wrong type, invalid domain, asymmetric or non-PSD matrix, bad `rate_unit` | Fix the inputs named in the message; use `--describe` for the contract |
| `undefined_calculation` | Quantity is undefined (perpetuity with `rate <= 0`, `growth_rate >= rate`, no real IRR, zero market variance, zero volatility for Sharpe) | Explain why it is undefined; do not substitute a different formula silently |
| `convergence_error` | Iterative solver could not bracket or converge | Report the failure; check that the inputs are economically plausible |
| `ambiguous_solution` | Several real IRRs exist; none is designated unique | Present all roots from `details.roots_periodic`, explain the ambiguity and recommend `mirr` |
| `calculation_error` | Numeric overflow, or exact IRR root isolation requested beyond 400 periods for non-conventional cash flows | For the degree limit use `mirr` or aggregate cash flows; for overflow check input magnitudes |

Never hide an error, never return a placeholder number, and never change the
user's inputs to force a calculation to succeed without saying so.

## Limitations

- No live data access and no currency conversion inside the calculator; the
  assistant must obtain and convert such inputs explicitly (see above).
- No taxes (other than the WACC tax shield) or inflation modelling.
- Bonds are fixed-coupon, option-free, single-currency and priced with compound
  fractional-period discounting (true yield); no default, credit spread, OAS,
  embedded options, ex-dividend periods, business-day adjustment or settlement
  lag (T+1/T+2) is modelled. Coupon schedules are stepped back from maturity
  and preserve end-of-month dates.
- The 30/360 implementation is the US (SIFMA bond basis) variant only; other
  30/360 variants (30E/360, actual/actual ISDA) are not provided.
- Exact IRR root isolation for non-conventional cash flows is limited to 400
  periods; conventional cash flows have no degree limit. Near-multiple IRR roots
  are flagged `ill_conditioned` because their value is inherently sensitive to
  cash-flow rounding; `mirr` is the stable alternative.
- DCF and DDM use annual cash flows; `mid_year_convention` shifts every flow
  (including the terminal value) half a period earlier, but no quarterly or
  monthly DCF model is provided.

## References

- `references/conventions.md` - rate, timing, compounding, currency and solver conventions
- `references/formulas.md` - formula, inputs and assumptions for every calculation
- `references/ratio-definitions.md` - ratio definitions and required inputs
