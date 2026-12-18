# FinTech Research Skills

Open-source, reusable AI Skills for financial research. Python performs every
numerical step; the assistant interprets requests, selects models and explains
results.

Planned Skills:

1. **Financial Calculator** - implemented in this repository
2. Financial Statement Analyzer - placeholder only
3. Stock Comparison - placeholder only
4. Financial Research Assistant - placeholder only

This release ships the Financial Calculator Skill only. No GUI, web application,
database, external API or runtime third-party dependency is used.

## Repository layout

```
.
|-- README.md
|-- requirements.txt                 # pytest (test dependency only)
|-- pytest.ini                       # pythonpath for the skill package
|-- skills/
|   |-- financial-calculator/        # implemented Skill (self-contained)
|   |   |-- SKILL.md                 # Skill definition and instructions for assistants
|   |   |-- references/
|   |   |   |-- conventions.md       # rate, timing, compounding, currency, solver conventions
|   |   |   |-- formulas.md          # formula reference for every calculation
|   |   |   `-- ratio-definitions.md # ratio definitions and required inputs
|   |   `-- scripts/
|   |       |-- calculate.py         # JSON-in / JSON-out CLI
|   |       `-- financial_calculator/
|   |           |-- __init__.py      # public exports
|   |           |-- core.py          # errors, validation, result envelope, percent conversion
|   |           |-- registry.py      # metadata registry and Calculator interface
|   |           |-- tvm.py           # time value of money
|   |           |-- corporate.py     # CAPM, cost of equity/debt, WACC
|   |           |-- valuation.py     # Gordon growth, terminal value, DCF, DDM
|   |           |-- bond.py          # fixed-coupon bond price, YTM, duration, convexity
|   |           |-- ratios.py        # profitability, liquidity, leverage, market ratios
|   |           `-- portfolio.py     # portfolio return, variance, volatility, beta, Sharpe
|   |-- financial-statement-analyzer/  # placeholder
|   |-- stock-comparison/              # placeholder
|   `-- financial-research-assistant/  # placeholder
|-- tests/                           # pytest suite (unit, reference, boundary, invalid, structure)
`-- examples/
    |-- natural_language_requests.md # request -> calculation mapping
    `-- demo.py                      # runnable Python API demo
```

## Installation

Runtime requirements: Python 3.10+ and the standard library only. No `pip
install` is needed to use the calculator.

For the test suite:

```bash
python -m pip install -r requirements.txt
```

## Quick start

### Command line

```bash
# Discover calculations
python skills/financial-calculator/scripts/calculate.py --list
python skills/financial-calculator/scripts/calculate.py --list --json --category time_value_of_money
python skills/financial-calculator/scripts/calculate.py --describe npv

# Run a calculation
python skills/financial-calculator/scripts/calculate.py \
  --input '{"calculation": "npv", "inputs": {"cash_flows": [-100, 60, 60], "rate": 0.10}}'

# Explicit percentage conversion (rate 8 means 8%)
python skills/financial-calculator/scripts/calculate.py \
  --input '{"calculation": "pv", "inputs": {"future_value": 1000, "rate": 8, "years": 5}, "rate_unit": "percent"}'
```

The CLI prints JSON. Exit codes: `0` success, `1` calculation or validation
error, `2` malformed request.

### Python API

```python
import sys
sys.path.insert(0, "skills/financial-calculator/scripts")

from financial_calculator import Calculator, npv, irr

envelope = Calculator.calculate("npv", {"cash_flows": [-100, 60, 60], "rate": 0.10})
print(envelope["result"]["npv"])          # 4.132231404958678
print(envelope["formula"])                # NPV = ...
print(envelope["assumptions"])            # list of assumptions

print(Calculator.value("fv", {"present_value": 1000, "rate": 0.08, "years": 5}))
print(npv([-100, 60, 60], 0.10)["result"]["npv"])

try:
    irr([-100, 230, -132])
except Exception as exc:
    print(type(exc).__name__, exc)        # AmbiguousSolutionError with roots 10% and 20%
```

Run the demo:

```bash
python examples/demo.py
```

## Standard result envelope

Every calculation returns a JSON-compatible object:

| Key | Content |
|---|---|
| `calculation` | Calculation name |
| `inputs` | Normalised inputs used, including `rate_unit_applied` |
| `result` | Named outputs |
| `units` | Unit for every output |
| `formula` | Formula or method |
| `assumptions` | Assumptions, conventions and limitations |

Errors raise typed exceptions (`InputValidationError`,
`UndefinedCalculationError`, `ConvergenceError`, `AmbiguousSolutionError`) and
the CLI returns `{"ok": false, "error": {"type", "message", "hint", "details"}}`.

## Key conventions

- **Decimal rates**: 8% is `0.08`. The calculator never guesses percentages.
  Conversion happens only when explicitly requested (`rate_unit="percent"` or
  `percent_to_decimal`). Only parameters marked as rates are converted.
- **No automatic rejection of rates >= 1**: each model validates only its own
  domain (for example `rate > growth_rate`, `rate / m > -1`, `rate > 0` for a
  level perpetuity).
- **Nominal vs effective rates**: nominal annual rates are converted to
  periodic rates by the stated frequency. When the frequency is 1 they coincide.
  IRR and YTM report both nominal and effective annual rates.
- **Cash-flow timing**: `npv` and `irr` use one cash flow per period with the
  first at `t = 0`; annuities support `end` and `begin`; DCF/DDM use end-of-year
  cash flows.
- **IRR ambiguity**: all real roots are isolated with a polynomial method. With
  multiple roots, `irr` raises `ambiguous_solution` and lists every root; it
  never presents one root as the unique answer. `irr_candidates` lists all roots.
- **Bond scope**: standard fixed-coupon bonds priced on a coupon date with an
  integer number of remaining periods. Date-based settlement, accrued interest,
  clean/dirty pricing between coupons and day-count conventions are a separate
  extension and are not approximated.
- **Portfolio matrices**: covariance matrices must be symmetric positive
  semidefinite. Singular PSD matrices are valid. Zero-variance portfolios return
  zero volatility; the Sharpe ratio is explicitly undefined for them.
- **No invented data**: missing inputs raise errors or appear in `skipped` for
  `financial_ratios`; no currency conversion is performed.

See `skills/financial-calculator/references/conventions.md` for details.

## Supported calculations (49)

| Category | Calculations |
|---|---|
| Time value of money | `pv`, `fv`, `npv`, `irr`, `irr_candidates`, `annuity_pv`, `annuity_fv`, `annuity_payment`, `perpetuity_pv`, `growing_perpetuity_pv`, `ear` |
| Corporate finance | `capm`, `cost_of_equity`, `after_tax_cost_of_debt`, `wacc` |
| Investment valuation | `gordon_growth`, `terminal_value`, `dcf`, `ddm` |
| Bond valuation | `bond_price`, `bond_ytm`, `current_yield`, `macaulay_duration`, `modified_duration`, `convexity` |
| Financial ratios | `gross_margin`, `operating_margin`, `net_margin`, `roa`, `roe`, `current_ratio`, `quick_ratio`, `cash_ratio`, `debt_to_equity`, `debt_to_assets`, `equity_multiplier`, `interest_coverage`, `pe_ratio`, `pb_ratio`, `ps_ratio`, `dividend_yield`, `ev_ebitda`, `peg_ratio`, `financial_ratios` |
| Portfolio and risk | `portfolio_return`, `portfolio_variance`, `portfolio_volatility`, `beta`, `sharpe_ratio` |

## Using the Skill from an AI assistant

`skills/financial-calculator/SKILL.md` contains the Skill definition:
frontmatter with name and description, triggering conditions, workflow for
selecting calculations, CLI/Python execution guidance, input validation rules,
output contract, error handling and limitations. Example natural language
requests are mapped to calculations in
`examples/natural_language_requests.md`.

## Integration with future Skills

The calculation package has no LLM-specific logic and can be imported directly
by other Skills. `describe_calculation(name)` and `list_specs()` return
structured metadata for every calculation: required and optional parameters,
types, units, rate conventions, outputs, formula, assumptions and primary output.
A future Financial Research Assistant can use this metadata to select
calculations, build inputs and interpret results without hard-coding formulas.

## Testing

```bash
python -m pytest
```

The suite covers textbook examples, independent reference formulas, boundary
cases (zero rates, singular covariance matrices, zero-variance portfolios,
double IRR roots), invalid inputs, numerical precision, solver cross-checks
(NPV at IRR equals zero, price at YTM equals market price, duration and
convexity against finite differences) and Skill structure validation.

## Limitations

- No live market data, currency conversion, inflation or tax modelling beyond
  the WACC tax shield.
- Bond calculations exclude date-based settlement and accrued interest between
  coupon dates.
- IRR roots are isolated numerically; near-multiple roots are ill-conditioned
  and roots are approximate within solver tolerance.
- DCF and DDM use end-of-year cash flows with no mid-year convention.
- `cost_of_equity` supports CAPM, dividend growth and bond yield plus risk
  premium only; no multi-factor models.
