# Financial Schema

Version 1.0. This document describes the canonical result produced by
`FinancialStatementAnalyzer.analyze()` and consumed by the Markdown report
builder and downstream Skills (Stock Comparison, Financial Research Assistant).

## Result envelope

| Key | Content |
|---|---|
| `schema_version` | `"1.0"` |
| `status` | `"ok"` for a completed analysis |
| `generated_at` | UTC timestamp of the run |
| `document` | `file_name`, `file_format`, `sha256`, `page_count`, `sheet_names`, `text_extraction` |
| `company` | identity, accounting standard evidence, reporting currency, reporting unit, fiscal year end |
| `periods` | ordered reporting periods (`id`, `fiscal_year`, `period_type`, `end_date`, `is_calendar_year`, `statements`) |
| `statements` | keyed by `income_statement`, `balance_sheet`, `cash_flow` |
| `ratios` | keyed by period id, then category (`profitability`, `liquidity`, `solvency`, `cash_flow`, `efficiency`) |
| `trends` | growth, margin changes, common-size, horizontal, CAGR, DuPont |
| `observations` | deterministic signals with direction, severity, message, evidence |
| `validation` | `checks` list and `summary` (`pass`, `fail`, `warning`, `skipped`, `total`) |
| `missing_data` | per statement/field/period reasons |
| `narrative_sections` | MD&A, notes, accounting policies, segment, estimates page ranges |
| `warnings` | extraction, mapping and consistency warnings |
| `limitations` | base limitations plus accounting-standard adapter limitations |

## Statement structure

```json
{
  "located": true,
  "statement_type": "income_statement",
  "scope": "consolidated",
  "title": "Consolidated Statements of Operations",
  "currency": "USD",
  "reporting_unit": "thousands",
  "unit_scale": 1000.0,
  "unit_evidence": "thousands",
  "currency_evidence": "dollar amounts present in a US filing (Form 10-K / SEC filing)",
  "periods": ["FY2025", "FY2024"],
  "period_metadata": {"FY2025": {"fiscal_year": 2025, "period_type": "annual", "end_date": "2025-12-31", "is_calendar_year": true}},
  "source_pages": [103],
  "source_sheets": [],
  "fields": {},
  "unmapped_row_count": 7,
  "unmapped_labels": [{"label": "Other gains/(losses), net", "row_count": 1}],
  "warnings": []
}
```

## Field entry

```json
{
  "label": "Revenue",
  "status": "extracted",
  "kind": "flow",
  "unit": "currency",
  "description": "Total revenue / net revenue / net sales / turnover (positive).",
  "values": {"FY2025": 982021000.0, "FY2024": 739016000.0},
  "provenance": {
    "FY2025": {
      "status": "extracted",
      "mapping_method": "exact:revenue",
      "aggregation": "single",
      "sources": [
        {
          "page": 103,
          "sheet": null,
          "raw_label": "Revenue",
          "raw_value": "982,021",
          "reported_value": 982021.0,
          "raw_unit": "thousands",
          "unit_scale": 1000.0,
          "value_before_scaling": 982021.0,
          "sign_adjusted": false,
          "note_ref": null
        }
      ]
    }
  }
}
```

- `status`: `extracted` (one or more reported rows), `derived` (computed from
  extracted fields by an explicit identity), or `provided` (pre-normalized JSON
  payload). A field that is not reported is omitted from `fields` and listed
  in `missing_data` with reason; it is `unavailable`, never zero.
- `kind`: `flow` (income statement and cash flow duration items), `stock`
  (balance sheet point-in-time items), `per_share`.
- `unit`: `currency` (values normalized to currency units, i.e. reported value
  x `unit_scale`) or `currency per share` (values are never multiplied by the
  reporting-unit scale, because EPS is quoted in currency per share even when
  the statement is presented in thousands or millions).
- `values`: keyed by period id. Periods without a value are omitted.

### Provenance rules

- Every extracted value has at least one source record with `page` (PDF) or
  `sheet` (Excel/CSV/JSON rows), `raw_label`, `raw_value` (printed token),
  `reported_value` (parsed value before sign normalization), `raw_unit`,
  `unit_scale`, `value_before_scaling`, `sign_adjusted`, and `note_ref`.
- `mapping_method` records how the row was matched: `exact:<alias>`,
  `prefix:<alias>`, `regex:<pattern>`, `subtotal_<method>:<alias>` (unlabeled
  section subtotal row), or `sum_of_components (<n> rows)`.
- Aggregated fields (`cost_of_revenue`, R&D, short-term investments,
  short-term debt, long-term debt) list every component source; the normalized
  value equals the sum of `value_before_scaling` x `unit_scale`.
- Derived fields add `derivation`, `input_fields`, `inputs` and the flattened
  `sources` of their input fields (each tagged with `field`):

```json
{
  "label": "Gross Profit (derived)",
  "status": "derived",
  "derivation": "gross_profit = revenue - cost_of_revenue",
  "input_fields": ["revenue", "cost_of_revenue"],
  "provenance": {
    "FY2025": {
      "status": "derived",
      "mapping_method": "derived",
      "aggregation": "derived",
      "formula": "gross_profit = revenue - cost_of_revenue",
      "input_fields": ["revenue", "cost_of_revenue"],
      "inputs": {"revenue": 982021000.0, "cost_of_revenue": 349007000.0},
      "sources": []
    }
  }
}
```

## Canonical fields

Income statement: `revenue`, `cost_of_revenue`, `gross_profit`,
`research_and_development_expenses`, `selling_and_marketing_expenses`,
`general_and_administrative_expenses`,
`selling_general_and_administrative_expenses`, `other_operating_expenses`,
`operating_expenses`, `operating_income`, `interest_expense`, `interest_income`,
`income_before_tax`, `income_tax_expense`, `net_income`,
`profit_attributable_to_owners`, `basic_eps`, `diluted_eps`.

Balance sheet: `cash_and_cash_equivalents`, `restricted_cash`,
`short_term_investments`, `accounts_receivable`, `inventory`,
`current_assets`, `non_current_assets`, `total_assets`, `accounts_payable`,
`short_term_debt`, `long_term_debt`, `total_debt` (derived),
`current_liabilities`, `non_current_liabilities`, `total_liabilities`,
`equity_attributable_to_owners`, `non_controlling_interests`,
`total_equity`, `total_liabilities_and_equity`.

Cash flow: `operating_cash_flow`, `investing_cash_flow`,
`financing_cash_flow`, `capital_expenditure`, `depreciation_and_amortization`,
`dividends_paid`, `share_repurchases`, `net_change_in_cash`,
`effect_of_exchange_rate_on_cash`, `cash_beginning_of_period`,
`cash_end_of_period`.

Sign conventions: expenses (`cost_of_revenue`, R&D, selling and
administrative, other operating expenses, operating expenses, `interest_expense`,
`capital_expenditure`, `dividends_paid`, `share_repurchases`,
`depreciation_and_amortization`) are positive magnitudes; `income_tax_expense`
is standardized so positive = expense and negative = benefit (parenthesized
IFRS/HKFRS tax expenses become positive, US GAAP expenses stay positive, and
benefit lines are negative); all other flow and stock fields keep their
reported sign (negative net income, negative equity and negative cash flows are
preserved). Reported pre-normalization values are retained in provenance
(`raw_value`, `reported_value`).

## Ratio entry

```json
{
  "status": "computed",
  "value": 0.644598,
  "reason": null,
  "calculator": "gross_margin",
  "method": "calculator",
  "formula": "Gross margin = (Revenue - Cost of goods sold) / Revenue",
  "inputs": {"revenue": 982021000.0, "cost_of_goods_sold": 349007000.0},
  "input_fields": ["revenue", "cost_of_revenue"],
  "display": "percent",
  "convention": "Gross margin = (Revenue - Cost of revenue) / Revenue",
  "periods_used": ["FY2025"],
  "basis": null
}
```

`basis` records the accounting basis where relevant: `consolidated` for ROA
and net margin, `parent_attributable` or `consolidated` for ROE and DuPont,
and `average` or `ending` for balance conventions; solvency equity multiplier
entries record `period_end` and clarify that they differ from the
average-balance DuPont equity multiplier. Skipped entries keep `value: null`
and a non-empty `reason`. `display` is `percent`, `multiple` or `currency`.
Ratios computed through the Financial Calculator record `calculator` and
`method: "calculator"`; direct computations record `method: "direct"` (or
`"composed"` for DuPont).

## Validation record

```json
{
  "check": "balance_sheet_identity",
  "statement": "balance_sheet",
  "period": "FY2025",
  "status": "pass",
  "message": "Total assets ... equal Total liabilities ... + Total equity ...",
  "inputs": {"total_assets": 2013659000.0, "total_liabilities": 2112966000.0, "total_equity": -99307000.0},
  "difference": 0.0,
  "tolerance": 2112966.0
}
```

Statuses: `pass`, `fail`, `warning`, `skipped`. Tolerances never modify values.

## Observation record

```json
{
  "code": "negative_operating_cash_flow",
  "direction": "negative",
  "severity": "watch",
  "category": "cash_flow",
  "period": "FY2025",
  "comparison_period": "FY2024",
  "message": "Operating cash flow was negative at -184,760 (USD thousands) for FY2025.",
  "evidence": {"operating_cash_flow": -184760000.0},
  "related_fields": ["operating_cash_flow"]
}
```
