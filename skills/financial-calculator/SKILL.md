---
name: financial-calculator
description: Performs accurate, auditable financial calculations using Python and the standard library only. Use when the user asks to compute or explain present value, future value, NPV, IRR, annuities, perpetuities, effective annual rate, CAPM, cost of equity, cost of debt, WACC, DCF, DDM, Gordon growth, terminal value, bond price, yield to maturity, current yield, duration, convexity, profitability, liquidity, leverage or market valuation ratios, expected portfolio return, portfolio variance or volatility, beta, or Sharpe ratio; or asks to value a bond, stock, project or portfolio from explicit inputs.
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
- "Calculate ROE, current ratio and P/E from these figures."
- "What is the Sharpe ratio for a 12% return, 3% risk-free rate, 18% volatility?"

Do **not** use it for live market data, data retrieval, currency conversion,
tax advice, accounting standard interpretation or forecasting that requires
information the user has not supplied. Missing inputs must be requested from
the user, never invented.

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

### Bond valuation (standard fixed-coupon, coupon-date model)

| Name | Use when the user asks for |
|---|---|
| `bond_price` | Bond price from coupon rate, face value, maturity and yield |
| `bond_ytm` | Yield to maturity from price |
| `current_yield` | Annual coupon divided by price |
| `macaulay_duration` | PV-weighted average time to cash flows |
| `modified_duration` | Price sensitivity to yield changes |
| `convexity` | Second-order price sensitivity |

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
- **Bond model scope.** `bond_price`, `bond_ytm`, duration and convexity price a
  fixed-coupon bond exactly on a coupon date with an integer number of remaining
  periods; accrued interest is zero and clean price equals dirty price.
  Date-based settlement, accrued interest between coupons and day-count
  conventions are a separate extension and are not approximated here.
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
| `ambiguous_solution` | Several real IRRs exist; none is designated unique | Present all roots from `details.roots_periodic` and explain the ambiguity |

Never hide an error, never return a placeholder number, and never change the
user's inputs to force a calculation to succeed without saying so.

## Limitations

- No live data, currency conversion, taxes (other than the WACC tax shield) or
  inflation modelling.
- Bond calculations exclude date-based settlement and accrued interest.
- IRR roots are isolated numerically; near-multiple roots are ill-conditioned
  and the reported roots are approximate within solver tolerance.
- DCF/DDM assume end-of-year cash flows with no mid-year convention.

## References

- `references/conventions.md` - rate, timing, compounding, currency and solver conventions
- `references/formulas.md` - formula, inputs and assumptions for every calculation
- `references/ratio-definitions.md` - ratio definitions and required inputs
