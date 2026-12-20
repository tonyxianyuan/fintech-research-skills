# Analysis Methods

All calculations are deterministic Python. Ratios already implemented in the
Financial Calculator Skill are executed through its registry
(`Calculator.calculate`), not re-implemented:
`gross_margin`, `operating_margin`, `net_margin`, `roa`, `roe`,
`current_ratio`, `quick_ratio`, `cash_ratio`, `debt_to_equity`,
`debt_to_assets`, `equity_multiplier`, `interest_coverage`.
DuPont composition and the efficiency/cash-flow metrics not present in the
calculator are computed directly with the formulas below and labelled
`method: "direct"`.

## Conventions

- Values are normalized to currency units before any calculation.
- Periods are canonicalized latest-first before ratio or trend calculation.
- Average balance convention (default): ratios combining a flow and a stock use
  `(current + prior) / 2` only when the prior period is the immediately
  preceding fiscal year of the **same period type**
  (`periods_comparable(current, prior)`). When that balance is unavailable the
  ratio is **skipped** with a reason naming the missing prior period; ending
  balances are never substituted silently.
- Alternative ending-balance convention: explicitly request
  `balance_basis="ending"` (Python) or `--balance-basis ending` (CLI). Affected
  ratios record `explicit ending-balance convention` in `convention`, and a
  limitation is added to the result.
- Every ratio entry is either `computed` (value + inputs + formula + periods
  used + `basis`) or `skipped` (reason). Missing inputs are never defaulted.
- EBIT proxy = reported `operating_income`; interest expense = reported
  `interest_expense` (HKFRS/IFRS `finance costs`).
- `total_debt` = derived from reported short-term debt + long-term debt
  components (lease liabilities excluded). If only one component is reported,
  the derived total is marked `incomplete` and a warning states that the
  missing component is excluded, not measured as zero.

## Profitability

| Ratio | Formula | Convention / notes |
|---|---|---|
| Gross margin | (Revenue - Cost of revenue) / Revenue | Calculator `gross_margin`; if cost of revenue is unavailable but gross profit is reported, reported gross profit / revenue is used and flagged. |
| Operating margin | Operating income / Revenue | Calculator `operating_margin`; operating income is the EBIT proxy. |
| Net profit margin | Net income / Revenue | Calculator `net_margin`; net income is consolidated (including NCI), `basis: "consolidated"`. |
| ROA | Net income (consolidated, including NCI) / Average total assets | Calculator `roa` with the average passed as `total_assets`; `basis: "consolidated"`; skipped when the prior comparable balance or net income is unavailable. |
| ROE | Profit attributable to owners / Average equity attributable to owners (preferred) **or** Net income / Average total equity (consolidated fallback) | Calculator `roe`; `basis` is `parent_attributable` when both parent profit and parent equity (current and prior average) are available, otherwise `consolidated`. Parent profit is never mixed with total equity. Skipped when average equity is zero or negative, or when the required inputs/average are unavailable. |
| DuPont | ROE = profit margin x asset turnover x equity multiplier (same basis as ROE) | Profit margin uses the ROE profit numerator; asset turnover = Revenue / Average total assets; equity multiplier = Average total assets / Average equity. Reconciles to the reported ROE; components record their basis and conventions. |

## Liquidity

| Ratio | Formula | Notes |
|---|---|---|
| Current ratio | Current assets / Current liabilities | Calculator `current_ratio`. |
| Quick ratio | (Current assets - Inventory) / Current liabilities | Calculator `quick_ratio`; skipped if inventory is unavailable (never assumed zero). |
| Cash ratio | Cash and cash equivalents / Current liabilities | Calculator `cash_ratio`; short-term investments are not included. |

## Solvency and leverage

| Ratio | Formula | Notes |
|---|---|---|
| Debt-to-equity | Total debt / Total equity (consolidated, including NCI) | Calculator `debt_to_equity`; skipped when equity <= 0; period-end balances. |
| Debt-to-assets | Total debt / Total assets | Calculator `debt_to_assets`. |
| Equity multiplier (solvency) | Total assets / Total equity | Calculator `equity_multiplier` using **period-end** values (`basis: "period_end"`). Distinct from the average-balance equity multiplier used inside DuPont/ROE; both labels state their convention. |
| Interest coverage | Operating income / Interest expense | Calculator `interest_coverage`; operating income is the EBIT proxy. Negative values are reported as computed. |

## Cash flow analysis

| Metric | Formula | Notes |
|---|---|---|
| Operating cash flow | Net cash from operating activities (as reported) | Signed. |
| Free cash flow | Operating cash flow - Capital expenditure | Capex is a positive magnitude (cash PP&E purchases). |
| OCF margin | Operating cash flow / Revenue | Requires positive revenue. |
| FCF margin | Free cash flow / Revenue | Requires free cash flow and positive revenue. |
| Cash conversion | Operating cash flow / Net income | Only when net income > 0; otherwise skipped as not meaningful. |
| FCF conversion | Free cash flow / Net income | Only when net income > 0. |
| Capex to revenue | Capital expenditure / Revenue | |
| Capex to OCF | Capital expenditure / Operating cash flow | Only when OCF > 0. |

## Efficiency

| Ratio | Formula | Notes |
|---|---|---|
| Asset turnover | Revenue / Average total assets | Skipped if prior comparable assets unavailable or average <= 0. |
| Receivables turnover | Revenue / Average accounts receivable | Skipped if prior comparable receivables unavailable or average <= 0. |
| Inventory turnover | Cost of revenue / Average inventory | Skipped if prior comparable inventory unavailable or average <= 0. |

## Historical trends

- **Comparability**: year-over-year growth and margin changes are computed only
  for adjacent chronological periods where `periods_comparable(current, prior)`
  holds (same `period_type`, consecutive fiscal years). Mixed period types
  (annual vs quarterly/half-year) and non-consecutive years produce
  `status: "not_comparable"` with a reason; they are never labelled
  year-over-year. Horizontal analysis and CAGR are skipped when period types
  are mixed.
- **Year-over-year growth**: `(current - prior) / prior` only when `prior > 0`
  and the periods are comparable.
  - `prior == 0`: `not_meaningful`, reason "Prior-period value is zero".
  - `prior < 0` (negative base): `not_meaningful`, reason "Prior-period value is negative";
    percentage growth is not reported because the sign makes it misleading.
    The absolute change `current - prior` is still reported.
  - Missing current or prior value: `unavailable` with the missing periods.
  - Growth is computed for comparable consecutive periods in chronological
    order and covers revenue, gross profit, operating income, net income, cost
    of revenue, R&D, selling and marketing, G&A, SG&A, operating expenses,
    interest expense, total assets, total equity, total debt, cash, accounts
    receivable, inventory, current assets, current liabilities, accounts
    payable, operating cash flow, capital expenditure, dividends paid, share
    repurchases, D&A and free cash flow.
- **Margin changes**: percentage-point differences (`(current - prior) x 100`),
  never percent changes, for gross, operating and net margin, ROA and ROE;
  requires comparable periods and both ratio values.
  Direction: `improved`, `deteriorated` or `unchanged`.
- **Common-size analysis**: income statement lines as a fraction of revenue;
  balance sheet lines as a fraction of total assets. Skipped when the base is
  missing or non-positive.
- **Horizontal analysis**: index = `value / base x 100` with the base being the
  earliest period with a value. Skipped when the base is zero or negative.
- **CAGR**: `(end / start) ^ (1 / years) - 1` where `years` is the difference
  in fiscal years between the earliest and latest periods with values. Requires
  at least two periods and positive start and end values; otherwise skipped
  with a reason.
- **DuPont trend**: per-period DuPont status, value and component values.

## Deterministic observations (financial signals)

Observations use deterministic thresholds and report evidence. They are not
scores, predictions, or conclusions of fraud, insolvency or misconduct.

| Code | Trigger | Direction |
|---|---|---|
| `revenue_growth` / `revenue_decline` | Revenue YoY growth > 0 / < 0 (computed only against positive base) | positive / negative |
| `margin_expansion` / `margin_compression` | Margin change >= +1.0 / <= -1.0 percentage points (gross, operating, net margin) | positive / negative |
| `leverage_increase` / `leverage_reduction` | Debt-to-assets relative change >= +20% and absolute change >= +0.02 / <= -20% and <= -0.02 | negative / positive |
| `liquidity_improvement` / `liquidity_deterioration` | Current ratio relative change >= +15% / <= -15% | positive / negative |
| `positive_operating_cash_flow` / `negative_operating_cash_flow` | OCF > 0 / < 0 | positive / negative |
| `positive_free_cash_flow` / `negative_free_cash_flow` | FCF > 0 / < 0 | positive / negative |
| `earnings_cash_divergence` | Net income > 0 and OCF < 0 | negative |
| `weak_cash_conversion` | Net income > 0, OCF > 0 and OCF / Net income < 0.7 | negative |
| `expense_growth_outpaces_revenue` | Expense growth > 20% and > 2 x revenue growth (or > 20% if revenue growth unavailable) | watch |
| `working_capital_shift` | AR or inventory growth magnitude >= 25% and absolute change >= 5% of revenue | watch (increase) / neutral |
| `low_interest_coverage` | Interest coverage < 1.0x | negative |
| `net_loss` | Net income < 0 | negative |
| `negative_equity` | Total equity < 0 | negative |

Each observation contains `code`, `direction` (`positive`, `negative`, `watch`,
`neutral`), `severity` (`info`, `watch`), `category`, `period`,
`comparison_period`, `message`, `evidence` and `related_fields`. Change-based
signals require a comparable prior period; without one, `comparison_period` is
null and no change signal is produced. The Markdown report lists `positive`
observations under Key Financial Strengths, `negative`/`watch` observations
under Potential Financial Risks, and `neutral` observations under a Neutral
Observations subsection of the risks section.
