# Accounting Conventions

This reference documents the deterministic conventions applied by the Python
engine. Conventions are fixed and recorded in the output; the engine never
guesses missing values or converts accounting standards into one another.

## 1. Accounting standard identification

Standards are identified only from document disclosures (earliest disclosed
reference wins; tie-break priority: US GAAP, HKFRS, IFRS, CAS). Listing market
and ticker are never used for this decision.

| Standard | Disclosure evidence (examples) | Adapter |
|---|---|---|
| US GAAP | "accounting principles generally accepted in the United States", "U.S. GAAP" | `us_gaap` |
| HKFRS | "HKFRS", "Hong Kong Financial Reporting Standards" | `hkfrs_ifrs` |
| IFRS | "IFRS Accounting Standards", "International Financial Reporting Standards" | `hkfrs_ifrs` |
| CAS | "China Accounting Standards", "Accounting Standards for Business Enterprises", 企业会计准则 | `cas` |
| unknown | none of the above | `generic` (universal aliases + warning) |

Adapters add standard-specific aliases and metadata (`presentation_notes`,
`non_comparable_metrics`, `limitations`). Field normalization is a presentation
mapping, **not** a claim that accounting measurements are equivalent across
standards. Amounts are never converted between standards.

Standard-specific notes:

- **US GAAP**: expenses by function; income tax signed (negative = benefit);
  stockholders' equity may be negative (deficit) and is preserved with sign;
  R&D is frequently a separate line; Form 10-K places MD&A (Item 7) before
  Financial Statements (Item 8).
- **HKFRS / IFRS**: expenses by nature; `finance costs` are used as the
  interest expense proxy (may include bank charges and other financing items);
  share of profit of associates and fair value gains sit outside operating
  profit for many issuers; R&D is not always a separate line; HKFRS is fully
  converged with IFRS.
- **CAS (baseline)**: common Chinese line items 营业收入, 营业成本, 营业利润,
  利润总额, 净利润, 归属于母公司所有者的净利润, 经营活动产生的现金流量净额
  and balance sheet totals; 营业总收入/营业总成本 subtotals are not treated as
  revenue/cost of revenue; 万元 (ten-thousands) units are not auto-scaled;
  coverage is a documented baseline, not exhaustive.

## 2. Currency

Supported reporting currencies: USD, HKD, CNY (RMB). Detection uses explicit
statement header tokens (`RMB`/`Renminbi`, `HK$`/`HKD`, `US$`/`USD`) or, for a
US filing only, dollar amounts in a document identified as a Form 10-K / SEC
filing. A bare `$` in a non-US document is not treated as USD. Never assume
HKD for a Hong Kong-listed company. Currency can be supplied explicitly via
`currency=` / `--currency`; it fills missing statement currencies only. An
override that conflicts with a detected or declared currency is rejected with
`currency_override_conflict` (no FX conversion is ever performed), and
company-level `reporting_currency` is always derived from the statement-level
currency so the two can never contradict each other.

## 3. Reporting units

| Header evidence | Canonical label | Scale |
|---|---|---|
| in units | units | 1 |
| in thousands, `'000` / `’000`, 千元 | thousands | 1,000 |
| in millions, `’Million`, 百万元 / 百萬元 | millions | 1,000,000 |
| in billions | billions | 1,000,000,000 |
| 亿元 / 億元 | hundred millions | 100,000,000 |

Normalized value = reported value x unit scale. If no unit is detected the
statement keeps `units` (scale 1) and a warning is emitted. Original value and
unit are always kept in provenance.

**Per-share exception**: EPS values are quoted in currency per share even when
the statement is presented in thousands or millions. Per-share fields are
therefore never multiplied by the unit scale.

## 4. Reporting periods

- Period columns are read from statement headers and labelled `FY2025`
  (annual), `HY2025` (half-year), `Q2025` (quarter), `9M2025` (nine months).
  Periods are then canonicalized latest-first (`fiscal_year`, end date, id)
  independently of the printed column order; ascending/unsorted inputs produce
  the same canonical period order and the same prior-period selection.
- Balance sheet amounts are point-in-time (`stock`) variables at the period end
  date; income statement and cash flow amounts are duration (`flow`) variables.
- Period end dates are derived from header month/day text when present
  (e.g. "As of December 31, 2025").
- Only identical period identifiers are compared across statements. A balance
  sheet with two years alongside three-year flow statements (common in US
  10-K filings) produces a `period_alignment` warning; FY2023 balance sheet
  checks are `skipped`, not failed.
- Prior-period selection for ratios and comparisons requires
  `periods_comparable(current, prior)`: the **same period_type** and a
  **consecutive fiscal year** (`current.fiscal_year == prior.fiscal_year + 1`).
  Annual vs quarterly, annual vs half-year and multi-year gaps are never
  compared as year-over-year changes; trend entries use status
  `not_comparable` with a reason, and observations are omitted. Horizontal and
  CAGR analysis are skipped when period types are mixed. Trailing-twelve-month
  (TTM) figures are not derived or inferred.
- Average-balance ratios require the prior comparable period balance. If it is
  unavailable the ratio is skipped with a reason; ending balances are never
  substituted silently. The alternative ending-balance convention is available
  only when explicitly requested (`balance_basis="ending"`, `--balance-basis
  ending`) and is recorded in every affected ratio convention and limitation.

## 5. Balance sheet section context

Labels such as `Borrowings` and `Notes payable` are ambiguous between current
and non-current liabilities. The row parser tracks section headers
(`current assets`, `non-current assets`, `current liabilities`,
`non-current liabilities`, `equity`, plus Chinese equivalents). Section context
resets after a `Total current liabilities` or `Total current assets` row, so
non-current items that follow without a repeated header (common in US filings)
are still identified by their explicit long-term labels. When a bare
`Borrowings`-type label appears without any section context it is skipped and
reported with a context warning instead of being guessed.

## 6. Sign conventions

| Field group | Convention |
|---|---|
| `cost_of_revenue`, `research_and_development_expenses`, `selling_and_marketing_expenses`, `general_and_administrative_expenses`, `selling_general_and_administrative_expenses`, `other_operating_expenses`, `operating_expenses`, `interest_expense`, `capital_expenditure`, `dividends_paid`, `share_repurchases`, `depreciation_and_amortization` | Positive expense / outflow magnitude. Parenthesized negatives are converted to positive; `sign_adjusted` is recorded in provenance. |
| `income_tax_expense` | Standardized across standards: **positive = tax expense, negative = tax benefit**. Parenthesized IFRS/HKFRS tax expense (e.g. "Income tax expense (47,448)") becomes positive expense; US GAAP positive expense stays positive; "Benefit from ..." lines are negative; mixed "Benefit from (provision for) income taxes" lines are sign-reversed; "(Benefit from) provision ..." labels already print benefits negative and are kept as reported. |
| All other fields | As reported: cost of revenue shown positive stays positive; net loss, negative equity, negative operating cash flow and negative EPS keep their minus sign. |

Every extracted source record preserves `raw_value` (printed token, including
parentheses) and `reported_value` (the parsed value before sign normalization),
so the original reported sign is always recoverable.

Dashes: a printed dash (`—`, `–`, `-`) in a value column is reported nil
(zero) with the original token retained in provenance. Blank or missing cells
are missing and never converted to zero.

## 7. Accounting identities and tolerances

- Balance sheet: Total assets = Total liabilities + Total equity.
- Gross profit: Gross profit = Revenue - Cost of revenue.
- Cash flow: Net change in cash = CFO + CFI + CFF, accepting either convention
  (FX effect already included in net change, as in some US filings, or reported
  separately and added afterwards, as in Tencent's statement).
- Cash roll-forward: beginning cash + net change (+ FX if separate) = ending cash.
- Tolerance: `max(2 reporting units, 0.1% of the largest input)` in currency
  units. Failures are reported; values are never adjusted.

## 8. Treatment of ambiguous or similar labels

- `Net income` / `Profit for the year` map to `net_income` (total, including
  non-controlling interests). `Profit attributable to equity holders / owners
  of the Company` maps to `profit_attributable_to_owners`. `Total
  comprehensive income` and `Other comprehensive income` are not mapped.
- `Total liabilities` and `Total liabilities and stockholders' equity` are
  distinct fields; the footing line never overwrites total liabilities.
- `Dividends paid` excludes dividends paid to non-controlling interests.
- `Share repurchases` excludes tax withholding on share settlement and
  share-award scheme purchases.
- `Capital expenditure` is cash purchases of property, plant and equipment
  (positive magnitude); intangible asset additions are excluded unless reported
  within the same line. Supplemental "accrued but not paid" amounts are excluded.
- `Total debt` is derived as the sum of reported short-term and long-term debt
  components. Lease liabilities, interest payable and other payables are
  excluded. When one component is not reported, the derived total uses the
  reported component only, is marked `incomplete: true` with
  `missing_components`, and emits a warning that the missing component is
  excluded and **not** measured as zero.
- Repeated rows with the same normalized label in an aggregated field are
  treated as repeated extraction artifacts: the first occurrence is kept and a
  warning records both locations; duplicates are never double-counted. Rows
  with distinct labels (for example two cost-of-revenue components) are summed
  normally.
- `operating_expenses` prefers a directly reported total operating-expense
  line. When absent it is derived from separately reported operating expense
  components, including `other_operating_expenses`; the formula and
  `derivation_note` record exactly which components were summed.
- Statement scope is tracked (`consolidated`, `parent_company` or
  `unspecified`). When multiple candidate statements exist for a type,
  consolidated statements are preferred; selecting a parent-company-only or
  unqualified statement emits a warning asking for scope verification.

## 9. Scanning and OCR

PDF parsing relies on the pypdf text layer. A document is rejected with error
code `ocr_required` when it has no usable text layer: multi-page documents need
meaningful text on at least two pages covering at least 10% of pages (for
example a scanned report with only a text cover page is rejected), in addition
to a minimum total character count. Missing text is never treated as missing
financial data.
