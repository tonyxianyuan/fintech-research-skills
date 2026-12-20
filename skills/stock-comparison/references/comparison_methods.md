# Comparison Methods

This document defines fundamental metrics, comparison status logic, materiality
screens, historical performance and risk formulas, and how cross-market and
accounting-standard differences are surfaced.

## 1. Fundamental metrics and sources

Financial statement parsing, normalization, validation, ratio computation and
trend calculation are delegated to the Financial Statement Analyzer. Stock
Comparison maps those normalized results into five categories; no ratio formula
is re-implemented.

| Category | Metric | Definition | Source |
|---|---|---|---|
| profitability | `revenue` | Reported revenue for the aligned period (reporting currency) | Analyzer income statement field |
| profitability | `revenue_growth` | `(Revenue_current - Revenue_prior) / Revenue_prior`, computed only against a positive prior-period base | Analyzer `trends.growth.revenue` |
| profitability | `gross_margin` | `(Revenue - Cost of revenue) / Revenue` | Calculator `gross_margin` via Analyzer |
| profitability | `operating_margin` | `Operating income / Revenue` | Calculator `operating_margin` via Analyzer |
| profitability | `net_margin` | `Net income (consolidated) / Revenue` | Calculator `net_margin` via Analyzer |
| profitability | `roa` | `Net income / Average total assets` (consolidated, including NCI) | Calculator `roa` via Analyzer |
| profitability | `roe` | Profit attributable to owners / average parent equity (preferred) or consolidated net income / average total equity; basis recorded | Calculator `roe` via Analyzer |
| liquidity | `current_ratio` | `Current assets / Current liabilities` | Calculator `current_ratio` |
| liquidity | `quick_ratio` | `(Current assets - Inventory) / Current liabilities`; skipped when inventory is missing | Calculator `quick_ratio` |
| liquidity | `cash_ratio` | `Cash and cash equivalents / Current liabilities` | Calculator `cash_ratio` |
| leverage | `debt_to_equity` | `Total debt / Total equity`; skipped when equity <= 0 | Calculator `debt_to_equity` |
| leverage | `debt_to_assets` | `Total debt / Total assets` | Calculator `debt_to_assets` |
| leverage | `interest_coverage` | `Operating income (EBIT proxy) / Interest expense` | Calculator `interest_coverage` |

`equity_multiplier` is available only in single-company Financial Statement
Analyzer results. It is not a comparison-mode metric and is not registered in
Stock Comparison's capability catalog.
| cash_flow | `operating_cash_flow` | Reported net cash from operating activities | Analyzer cash flow metric |
| cash_flow | `free_cash_flow` | `Operating cash flow - Capital expenditure` | Analyzer cash flow metric |
| cash_flow | `cash_flow_growth` | Year-over-year growth in operating cash flow against a positive base | Analyzer `trends.growth.operating_cash_flow` |
| cash_flow | `cash_conversion` | `Operating cash flow / Net income`; skipped when net income <= 0 | Analyzer cash flow metric |
| efficiency | `asset_turnover` | `Revenue / Average total assets` | Analyzer direct calculation |
| efficiency | `receivables_turnover` | `Revenue / Average accounts receivable` | Analyzer direct calculation |
| efficiency | `inventory_turnover` | `Cost of revenue / Average inventory` | Analyzer direct calculation |

Conventions inherited from the analyzer:

- Income statement and cash flow values are normalized to currency units;
  per-share values are not scaled by reporting unit.
- Average-balance ratios (ROA, ROE, turnover) require the immediately preceding
  fiscal-year balance of the same period type and are skipped when it is
  unavailable (ending balances only with explicit `balance_basis="ending"`).
- ROE basis is recorded (`parent_attributable` or `consolidated`); comparing
  companies with different bases yields `not_comparable` with a reason.
- `total_debt` derived from only one reported component is marked incomplete by
  the analyzer (and preserved from pre-normalized payload flags) and causes
  enterprise value, EV/EBITDA and the `debt_to_equity` / `debt_to_assets`
  ratios to be `incomplete`. Partial debt-ratio values are kept only as
  `provisional_value` and are not treated as fully verified.
- Copied ratio and growth entries retain input values and are annotated with
  statement provenance (`sources`: statement, field, period, raw label/value,
  page or sheet, mapping method) for their underlying input fields.
- Growth, average-balance and turnover ratios use the note's input field names
  and both current and prior periods where applicable; missing provenance is
  recorded as `unavailable` and never fabricated.
- Growth is only computed for consecutive fiscal years of the same period type
  and a positive prior base; negative or zero bases yield skipped metrics with
  the analyzer's reason.

## 2. Period alignment

- Each company reports normalized periods (for example `FY2025`, `FY2024`).
- If `period` is requested, it must exist in at least one supplied dataset and
  is used for every company that reports it; companies lacking it produce
  incomplete/not comparable rows with reasons.
- If `period` is omitted, the latest period id common to all companies that
  supplied financial data is selected.
- If no common period exists, the alignment status is `not_aligned`:
  per-company metrics use each company's own latest period for transparency,
  but every cross-company financial comparison row is `not_comparable` with the
  alignment reason and no differences are computed.
- Different fiscal year ends (for example December vs September) are flagged in
  `reporting_periods.fiscal_year_end_aligned` and as caveats; alignment is not
  silently assumed to cover the same calendar window.

## 3. Comparison row status logic

For each metric across companies:

1. Collect per-company entries. Missing entries are treated as `skipped`.
2. If no company has a computed value:
   - any `invalid_input` entry -> row `invalid_input`;
   - otherwise `not_comparable` (basis/period mismatch) or `incomplete` or
     `skipped`, with combined reasons.
3. If at least one computed value exists:
   - periods not aligned -> `not_comparable`;
   - accounting bases differ (for example ROE parent vs consolidated) ->
     `not_comparable`, values shown, no differences;
   - currency metric without a common currency or `comparison_currency` +
     FX -> `not_comparable`, values shown, no differences;
   - every company computed -> `computed`;
   - some companies missing a computed value -> `incomplete` with reasons for
     the missing companies; differences are computed among available companies
     relative to the first computed company.
4. Accounting standard differences (US GAAP vs HKFRS/IFRS/CAS) and unknown
   standards add caveats but do not block computation unless the basis or
   period is incompatible.
5. Differences: `absolute = value - base_value`,
   `relative = absolute / abs(base_value)`; when the base is zero, relative is
   `null` with `relative_note = "Base value is zero; relative difference is undefined."`.

## 4. Key Differences and materiality

`comparison_results.key_differences` lists factual differences that pass
deterministic materiality screens, sorted by magnitude and capped at 12 items.
Each item separates:

- `observation`: factual values and the largest difference versus the base;
- `interpretation`: a neutral trade-off prompt from the metric catalog (for
  example higher P/E may reflect growth expectations, earnings quality or
  market pricing and is not a valuation verdict);
- `caveats`: accounting, basis, period, currency and date caveats from the row.

Materiality screens (not conclusions):

| Display | Screen |
|---|---|
| `percent` (ratio/growth/yield) | absolute difference >= 5.00 percentage points or relative difference >= 25% |
| `multiple` | relative difference >= 20% or absolute difference >= 0.50x |
| `number` (beta, Sharpe) | relative difference >= 25% or absolute difference >= 0.30 |
| `currency` | relative difference >= 15% |

No rule such as "lower P/E is always better" or "higher margin is always
better" is applied. The Skill does not produce buy/sell recommendations.

## 5. Historical price performance

Conventions (applied per company series):

- **Price basis**: `close` by default (price return; dividends excluded).
  `adjusted_close` only when `options.use_adjusted_close=true`; the dataset's
  `adjustment_method` is recorded when supplied and noted when absent.
- **Returns**: between consecutive valid observations (after sorting by date and
  omitting dates with missing prices):
  - simple return `P_t / P_{t-1} - 1`;
  - log return `ln(P_t / P_{t-1})`.
- **Cumulative return**: `P_last / P_first - 1` over the series window.
- **Annualized return**: `(1 + cumulative_return) ** (365.25 / calendar_days) - 1`
  where `calendar_days` is the elapsed calendar days between first and last
  observations. Zero-day windows are skipped.
- **Annualized volatility**: sample standard deviation (`n - 1`) of periodic
  simple returns multiplied by `sqrt(annualization_periods)` (default `252`).
  Two returns (three observations) are the minimum; zero volatility is a valid
  computed value (0.0), and the annualization convention is recorded.
- **Maximum drawdown**: maximum over the window of `1 - Price_t / running peak`;
  reported as a positive fraction with peak and trough dates.
- **Sharpe ratio**: `(annualized_return - risk_free_rate) / annualized_volatility`
  via the Financial Calculator `sharpe_ratio`; requires a user-supplied annual
  decimal risk-free rate (greater than -1) and positive volatility. Skipped
  otherwise with the reason.
- **Missing/duplicate/invalid handling**: unsorted rows are sorted (warning);
  identical duplicate dates are deduplicated (warning); conflicting duplicates
  invalidate the series; missing close prices are omitted without
  interpolating or forward-filling; non-positive prices, malformed dates,
  invalid tickers and mixed currencies make the series `invalid_input`.
- **Cross-currency interpretation**: every return and risk entry states that
  returns use the series' local trading currency without FX translation.
  Historical comparison rows (`cumulative_return`, `annualized_return`) always
  carry a local-currency caveat; when trading currencies differ or are unknown,
  an additional caveat names the currencies and states that FX translation
  and currency effects are excluded.
- **Relative performance** (`historical_comparisons.relative_performance`):
  for each non-base company, prices are aligned on common dates (at least two)
  and cumulative returns over that common window are differenced
  (`company - base`). `base_currency` and `company_currency` are recorded;
  trading currencies are not translated and caveats state local-currency
  returns, differing currencies or unknown currency.

No universal trading calendar is assumed: US and Hong Kong holidays are handled
by date intersection rather than filling missing sessions.

## 6. Risk comparison

- **Pairwise correlation**: Pearson correlation of simple returns computed
  between consecutive common observation dates for each pair. Requires at least
  three common dates (two returns) and non-zero variance in both series;
  otherwise `skipped` with observations and reason. Correlation is clamped to
  [-1, 1] against floating-point drift and is linear co-movement only.
- **Beta**: for each company with a benchmark price series, align company and
  benchmark prices on common dates, compute simple returns between consecutive
  common dates, and execute the Financial Calculator `beta`
  (`Cov(R_asset, R_benchmark) / Var(R_benchmark)`, sample statistics). Returns
  are local currency; currency translation is not applied. When company and
  benchmark trading currencies differ (or are unknown), an explicit assumption
  states that beta includes currency movement (or that currency effects cannot
  be verified). Benchmark choice, source, company currency, benchmark currency,
  window and observation count are recorded; `sources` include both the company
  price series and benchmark metadata. Skipped when no benchmark is supplied,
  fewer than three common dates exist, or benchmark variance is zero (calculator
  error becomes the skip reason).
- **Correlations**: pair records include `sources` for both price series,
  `currencies` for both companies and an explicit local-currency caveat when
  trading currencies differ or are unknown.
- **Risk comparison rows**: annualized volatility, maximum drawdown, Sharpe
  ratio and beta share the generic comparison row structure. When trading
  currencies differ or are unknown across computed series, risk rows carry a
  caveat that risk statistics use local-currency price returns and do not
  translate currency effects.

## 7. Cross-market comparisons (US vs HK)

- Original currencies, accounting standards and reporting units are preserved.
- Financial metrics are compared only after period alignment; different fiscal
  year ends are flagged.
- Unit normalization is performed by the Financial Statement Analyzer
  (reported values scaled to currency units; EPS not scaled).
- Market price and statement currency mismatches are handled only through
  explicit FX records; missing FX skips the affected metric.
- US GAAP vs HKFRS/IFRS differences are flagged as caveats on every
  statement-dependent comparison row; the analyzer's `non_comparable_metrics`
  notes are appended to `limitations`.
- Historical relative performance compares local-currency price returns; FX
  effects are excluded and stated as a caveat.

## 8. Report rendering rules

- Sections included: 1 Executive Summary, 2 Company Overview, 3 Financial
  Performance Comparison, 4 Profitability Comparison, 5 Liquidity and Leverage
  Comparison, 6 Cash Flow Comparison, 7 Valuation Comparison (sections 3-7 only
  when fundamental analysis ran and has computed values), 8 Historical Stock
  Performance, 9 Risk Comparison (only when historical analysis produced
  results), 10 Key Differences, 11 Data Quality and Limitations, 12 Sources and
  Methodology.
- Percentages are displayed with two decimals (`40.00%`), multiples as `1.52x`,
  currency values with currency code and two decimals, unitless numbers with
  two decimals, and differences with explicit sign (`+5.00 pp`, `+2.00x`).
- Non-computed rows are rendered as `n/a` with status and reason notes below
  the table; no value is ever replaced with zero or fabricated.
- The report distinguishes factual observations, deterministic calculations and
  neutral interpretation prompts, and states that it is not investment advice.
