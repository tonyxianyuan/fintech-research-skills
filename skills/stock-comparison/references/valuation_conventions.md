# Valuation Conventions

This document defines every valuation metric produced by the Stock Comparison
Skill, its inputs, units, edge-case handling and FX rules. All metrics are
deterministic functions of user-supplied data; no market data or forecast is
retrieved or invented.

## 1. Inputs

- **Market snapshot** (per company): `observation_date`, `price`, `currency`,
  `shares_outstanding`, `share_class`, `source`, `data_timestamp`, optional
  `market_cap`, optional `forward_eps` (+ period/source), optional snapshot FX.
- **Normalized financial statements** from the Financial Statement Analyzer:
  `reporting_currency`, aligned reporting period fields (`revenue`,
  `basic_eps`, `equity_attributable_to_owners`, `total_equity`,
  `total_debt`, `cash_and_cash_equivalents`, `operating_income`,
  `depreciation_and_amortization`) and statement provenance.

The market snapshot price uses the trading currency; statement values use the
reporting currency (which may differ for Hong Kong issuers reporting in CNY or
USD while trading in HKD). Market and statement values are matched only after
explicit FX conversion.

## 2. Currency matching and FX conversion

- Currencies supported: `USD`, `HKD`, `CNY` (`RMB` is accepted as an alias).
- A conversion requires a user-supplied FX record with:
  `source_currency`, `target_currency`, `rate` (`1 source = rate target`),
  `rate_date` and `source`. No rate is fetched, inferred or inverted.
- Every converted metric records a `conversion` object with source currency,
  target currency, rate, rate date, rate source, direction label and formula.
- When several FX records exist for the directed pair, the latest `rate_date`
  is used and recorded. Snapshot-level `exchange_rate` fields create an FX
  record only when rate, target currency, date and a rate source (or snapshot
  source) are all present.
- If an FX record is missing for a required conversion, the affected metric is
  `skipped` with a reason naming the currency pair; no approximate conversion
  is performed. Currency-independent ratios (for example P/E when price is
  already in the reporting currency, or cross-company margin comparisons) are
  unaffected.
- Cross-company comparison of currency amounts (`market_cap`, `eps`,
  `enterprise_value`, `revenue`, `operating_cash_flow`, `free_cash_flow`)
  requires either one common currency or an explicit `comparison_currency`
  option plus FX records for every company. Otherwise the comparison row is
  `not_comparable` with both original-currency values visible.

## 3. Share counts, share classes and dates

- Market capitalization uses `price x shares_outstanding` from the same
  snapshot record so price and share count share one observation date. If the
  snapshot also supplies `market_cap`, the computed value is used and any
  difference larger than `max(1.0, 0.5% of reported)` raises a
  `market_cap_mismatch` warning; the reported value is retained in
  `reported_market_cap`.
- `share_class` is recorded (default `unspecified`). Multiple share classes or
  dual-class structures are not automatically combined; the user supplies the
  share count that matches the intended security.
- Reporting-period values (EPS, revenue, book equity, total debt, cash) are
  period-end or period-weighted as reported by the Financial Statement
  Analyzer. The snapshot observation date and the reporting period end date
  are both recorded; mixing them is documented in metric conventions and is
  never presented as a same-date valuation.

## 4. Definitions and formulas

| Metric | Definition | Source / calculator | Display |
|---|---|---|---|
| `market_cap` | Share price x shares outstanding (trading currency) | Direct from snapshot | currency |
| `eps` | Reported `basic_eps` for the aligned period (reporting currency) | Financial Statement Analyzer | currency per share |
| `pe_ratio` | Share price (converted to reporting currency) / basic EPS of the aligned annual period | Financial Calculator `pe_ratio` | multiple |
| `forward_pe` | Share price (reporting currency) / user-supplied annual `forward_eps` forecast | Financial Calculator `pe_ratio` | multiple |
| `earnings_yield` | Basic EPS of the aligned annual period / share price (reporting currency) | Direct (inverse of P/E) | percent |
| `pb_ratio` | Share price (reporting currency) / (book equity / snapshot shares) | Financial Calculator `pb_ratio` | multiple |
| `ps_ratio` | Share price (reporting currency) / (annual revenue / snapshot shares) | Financial Calculator `ps_ratio` | multiple |
| `enterprise_value` | Market capitalization (reporting currency) + total debt - cash and cash equivalents | Direct | currency |
| `ev_ebitda` | Enterprise value / (operating income + positive D&A of the same annual period) | Financial Calculator `ev_ebitda` | multiple |

Details and edge cases:

- **Annual vs Trailing P/E**: `pe_ratio` is an annual-basis Trailing P/E that
  requires strictly positive basic EPS of the aligned **annual** reporting
  period (`period_type="annual"`). TTM earnings are not constructed by summing
  quarters and interim/partial-period EPS is never annualized; if the aligned
  period is half-year, quarter, nine-month or of unknown type, `pe_ratio` is
  `skipped` with a reason naming the period and period type. The metric entry
  records `period_type` and `earnings_basis="reported annual basic EPS (TTM not
  constructed)"`. Negative or zero annual EPS yields `skipped` ("not meaningful
  with non-positive EPS"); the value is not forced negative. Diluted EPS is
  not substituted for basic EPS. Reported `eps` itself is shown for the aligned
  period with its period id even when that period is interim.
- **Forward P/E** is computed only when the snapshot contains `forward_eps`.
  Without it the metric is `skipped` ("No explicit forward EPS forecast was
  supplied"), never estimated or annualized. Forecast period and source are
  recorded. The supplied forward EPS is interpreted as an annual forecast in
  the reporting currency and is not FX-converted.
- **Earnings yield** uses annual basic EPS (inverse of the annual-basis P/E),
  includes negative values for loss-making companies, and is `skipped` for
  non-annual periods for the same reason as trailing P/E.
- **Book equity** prefers `equity_attributable_to_owners`, then `total_equity`.
  The selected basis is recorded. Non-positive book equity yields a `skipped`
  P/B. Book value is a point-in-time balance, so P/B remains available for
  interim periods (with the date-mixing convention recorded).
- **P/S** requires an annual period, positive revenue and shares outstanding;
  non-annual revenue is not annualized and P/S is `skipped` for interim or
  partial periods. Sales per share divides annual revenue by snapshot shares;
  the date-mixing convention is recorded in assumptions.
- **Enterprise value** = market capitalization (converted to the reporting
  currency when needed) + `total_debt` - `cash_and_cash_equivalents` from the
  same aligned period and reporting currency. It is `incomplete` when:
  - `total_debt` is unavailable for the period, or
  - the Financial Statement Analyzer (or a pre-normalized payload flag
    preserved by the adapter) marked `total_debt` incomplete because it was
    derived from only one reported debt component, or
  - `cash_and_cash_equivalents` is unavailable.
  In those cases EV/EBITDA that depends on EV is also `incomplete`. EV excludes
  short-term investments and lease liabilities, and does not adjust for
  non-controlling interests. Because market capitalization is point-in-time
  while debt and cash are period-end, EV remains available for interim periods
  with the date-mixing convention recorded.
- **Incomplete debt and fundamental ratios**: when `total_debt` is flagged
  incomplete, `debt_to_equity` and `debt_to_assets` are marked `incomplete`
  instead of `computed`, with the missing component names in the reason and
  the partial value retained only as `provisional_value`; they are not treated
  as fully verified.
- **EBITDA denominator consistency**: EBITDA = reported `operating_income`
  (EBIT proxy) + positive `depreciation_and_amortization` magnitude from the
  same aligned **annual** reporting period and reporting currency as EV. If
  either input is missing, EV/EBITDA is `skipped` (D&A is never assumed zero).
  A negative D&A value is rejected as `skipped` rather than silently reducing
  EBITDA. Non-annual periods skip EV/EBITDA because interim EBITDA is not
  annualized and TTM EBITDA is not constructed. Non-positive EBITDA yields
  `skipped`. The entry records `denominator_currency`, `operating_income`,
  `depreciation_and_amortization` and `ebitda`.
- **Zero denominators**: zero or negative EPS/equity/revenue/EBITDA produce
  explicit skipped statuses; the calculator's validation errors are converted
  into skip reasons rather than replaced by zero.

## 5. Status semantics

| Status | Meaning |
|---|---|
| `computed` | All required inputs are valid, currencies are compatible or explicitly converted, the required period is annual where the metric uses flow amounts, and the calculator returned a finite value |
| `skipped` | Not meaningful or missing optional/required input; `reason` explains why (for example negative EPS P/E, missing forward EPS, missing FX rate, interim-period P/E/P/S/EV/EBITDA, negative D&A) |
| `incomplete` | Input exists but partial data prevents a safe calculation (EV / EV/EBITDA with partial debt or missing cash, debt ratios with partial debt); `reason` explains what is missing |
| `invalid_input` | Snapshot failed validation (missing price/currency/date, non-positive price, ticker mismatch); all valuation metrics are invalid for that company |
| `not_comparable` | Used on comparison rows when periods differ, accounting bases differ or currencies cannot be matched without FX; values remain visible when computed |

## 6. Comparison semantics

- Each valuation metric is compared only when every company has a computed
  value, the aligned reporting periods are identical, accounting bases match
  and currency comparability holds. Otherwise the row is `incomplete` (some
  companies missing) or `not_comparable` (systematic mismatch) with reasons.
- Differences are expressed relative to the first company that has a computed
  value: `absolute = value - base_value` and
  `relative = absolute / abs(base_value)` (undefined when the base is zero).
  These are factual differences, not rankings.
- Accounting standard differences (for example US GAAP vs HKFRS) are flagged
  as caveats for statement-dependent multiples (EPS, P/E, P/B, P/S, EV/EBITDA)
  and do not block computation unless the accounting basis differs.
- Observation dates that differ across snapshots are flagged as a caveat for
  statement-dependent multiples.
- Market capitalization comparisons are not annotated with accounting-standard
  caveats because market capitalization does not depend on financial statement
  measurement.
