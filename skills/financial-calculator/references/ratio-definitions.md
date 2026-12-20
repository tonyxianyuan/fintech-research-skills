# Ratio Definitions

All ratios are decimal fractions: `0.40` means 40%. Inputs are amounts in one
consistent currency. Denominators marked "> 0" raise `input_validation_error`
when zero or negative. Numerator values may be negative where economically
possible (for example a net loss).

## Profitability

| Name | Formula | Required inputs | Notes |
|---|---|---|---|
| `gross_margin` | `(revenue - cost_of_goods_sold) / revenue` | `revenue` (> 0), `cost_of_goods_sold` | COGS may exceed revenue |
| `operating_margin` | `operating_income / revenue` | `revenue` (> 0), `operating_income` | Operating income may be negative |
| `net_margin` | `net_income / revenue` | `revenue` (> 0), `net_income` | Net income may be negative |
| `roa` | `net_income / total_assets` | `net_income`, `total_assets` (> 0) | Pass average assets as `total_assets` to use averages |
| `roe` | `net_income / shareholders_equity` | `net_income`, `shareholders_equity` (> 0) | Not meaningful with negative book equity; rejected |

## Liquidity

| Name | Formula | Required inputs | Notes |
|---|---|---|---|
| `current_ratio` | `current_assets / current_liabilities` | `current_assets`, `current_liabilities` (> 0) | |
| `quick_ratio` | `(current_assets - inventory) / current_liabilities` | `current_assets`, `inventory` (>= 0), `current_liabilities` (> 0) | Prepaid expenses are not removed |
| `cash_ratio` | `cash_and_equivalents / current_liabilities` | `cash_and_equivalents` (>= 0), `current_liabilities` (> 0) | |

## Leverage

| Name | Formula | Required inputs | Notes |
|---|---|---|---|
| `debt_to_equity` | `total_debt / shareholders_equity` | `total_debt` (>= 0), `shareholders_equity` (> 0) | |
| `debt_to_assets` | `total_debt / total_assets` | `total_debt` (>= 0), `total_assets` (> 0) | |
| `equity_multiplier` | `total_assets / shareholders_equity` | `total_assets` (> 0), `shareholders_equity` (> 0) | |
| `interest_coverage` | `ebit / interest_expense` | `ebit`, `interest_expense` (> 0) | EBIT may be negative |

## Market valuation

| Name | Formula | Required inputs | Notes |
|---|---|---|---|
| `pe_ratio` | `price_per_share / earnings_per_share` | `price_per_share` (> 0), `earnings_per_share` (> 0) | Loss-making firms have no meaningful P/E; rejected |
| `pb_ratio` | `price_per_share / book_value_per_share` | `price_per_share` (> 0), `book_value_per_share` (> 0) | |
| `ps_ratio` | `price_per_share / sales_per_share` | `price_per_share` (> 0), `sales_per_share` (> 0) | |
| `dividend_yield` | `dividend_per_share / price_per_share` | `dividend_per_share` (>= 0), `price_per_share` (> 0) | |
| `ev_ebitda` | `enterprise_value / ebitda` | `enterprise_value`, `ebitda` (> 0) | |
| `peg_ratio` | `pe_ratio / (earnings_growth_rate * 100)` | `pe_ratio` (> 0), `earnings_growth_rate` (> 0) | Growth is a decimal; multiplying by 100 expresses it in percentage points |

## Batch interface: `financial_ratios`

Parameter: `inputs` - a mapping using the input names above. Allowed keys:

`revenue`, `cost_of_goods_sold`, `operating_income`, `net_income`,
`total_assets`, `shareholders_equity`, `current_assets`, `inventory`,
`current_liabilities`, `cash_and_equivalents`, `total_debt`, `ebit`,
`interest_expense`, `price_per_share`, `earnings_per_share`,
`book_value_per_share`, `sales_per_share`, `dividend_per_share`,
`enterprise_value`, `ebitda`, `earnings_growth_rate`.

Result:

- `computed`: object mapping ratio name to decimal value
- `skipped`: object mapping ratio name to a reason (`missing inputs: ...` or a
  validation message such as negative equity)
- `computed_count`, `skipped_count`

The only derived input: if `pe_ratio` is not supplied but `price_per_share` and
`earnings_per_share` are, `peg_ratio` reuses the `pe_ratio` computed from them.
Unknown input names are rejected. Other missing inputs are never inferred or
defaulted.

`earnings_growth_rate` inside `inputs` is a decimal (10% = `0.10`) in the
default decimal mode. The registry declares it as the batch object's only rate
key, so when `rate_unit="percent"` is requested it is divided by 100 along
with every other rate parameter; amounts, multiples and weights are untouched.
