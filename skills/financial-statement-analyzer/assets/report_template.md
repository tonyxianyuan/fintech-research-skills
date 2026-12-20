# {{company_name}} - Financial Statement Analysis Report

_Schema {{schema_version}}; generated {{generated_at}} by the deterministic Financial Statement Analyzer._

## 1. Company Overview

| Item | Value |
|---|---|
| Company name | {{name}} |
| Ticker | {{ticker}} |
| Listing market | {{listing_market}} |
| Accounting standard | {{accounting_standard}} |
| Accounting adapter | {{accounting_adapter}} |
| Reporting currency | {{reporting_currency}} |
| Reporting unit | {{reporting_unit}} |
| Fiscal year end | {{fiscal_year_end}} |
| Source document | {{file_name}} ({{file_format}}) |

Accounting standard evidence: {{evidence}}

Reporting periods:
{{periods}}

Narrative sections located (context only): {{narrative_sections}}

## 2. Financial Data Summary

Amounts in the detected reporting unit per statement; `*` marks derived
fields; `n/a` marks fields that were not reported or not mapped (never zero).

### Income Statement

{{income_statement_table}}

### Balance Sheet

{{balance_sheet_table}}

### Cash Flow Statement

{{cash_flow_table}}

## 3. Profitability Analysis

{{profitability_table}}

DuPont components:
{{dupont_table}}

## 4. Liquidity Analysis

{{liquidity_table}}

## 5. Solvency and Leverage Analysis

{{solvency_table}}

## 6. Cash Flow Analysis

{{cash_flow_metrics_table}}

## 7. Historical Trend Analysis

### Year-over-year growth

{{growth_table}}

Growth is computed only against a positive prior-period base; `n/m` marks a
negative or zero base.

### Margin changes (percentage points)

{{margin_change_table}}

### Common-size analysis

{{common_size_table}}

### Compound annual growth rate (CAGR)

{{cagr_table}}

## 8. Key Financial Strengths

{{strengths}}

## 9. Potential Financial Risks

{{risks}}

Neutral deterministic observations (when present) are listed in a Neutral
Observations subsection here.

_These are deterministic signals computed from reported figures and are not
predictions, allegations or conclusions of fraud or insolvency._

## 10. Data Limitations and Sources

- Source file: {{file_name}} ({{file_format}}), SHA-256 {{sha256}}.

### Validation results

{{validation_summary}}

{{validation_checks}}

### Missing data

{{missing_data}}

### Warnings

{{warnings}}

### Limitations

{{limitations}}
