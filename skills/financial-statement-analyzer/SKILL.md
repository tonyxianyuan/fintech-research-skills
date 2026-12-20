---
name: financial-statement-analyzer
description: Deterministic financial statement extraction, normalization, validation and analysis for US and Hong Kong annual reports and financial statements (PDF, Excel .xlsx, CSV, JSON; English, Traditional Chinese, Simplified Chinese; US GAAP, HKFRS, IFRS, CAS). Use when the user asks to read a 10-K, annual report or financial statements, extract revenue, cost of revenue, gross profit, operating income, net income, EPS, assets, liabilities, equity, debt or cash flow figures, verify accounting identities, compute profitability, liquidity, solvency, cash flow or efficiency ratios, analyze multi-year trends, common-size or DuPont analysis, trace values to source pages, or produce a structured JSON or Markdown financial analysis report.
---

# Financial Statement Analyzer

## What this skill does

Turns financial statements and annual reports into a validated, traceable
structured analysis. Python (standard library + `pypdf` for PDF text
extraction) performs every extraction, normalization, validation and
calculation step; the assistant interprets the structured result for the user.
No LLM calls, no external financial data APIs, no GUI, no database.

The Skill lives under `skills/financial-statement-analyzer/`:

- `scripts/financial_statement_analyzer/` - importable Python package
- `scripts/analyze.py` - command-line entry point (JSON or Markdown output)
- `references/` - schema, accounting conventions, field mappings, methods, output format
- `assets/report_template.md` - Markdown report skeleton

Supported inputs:

- Text-based PDF annual reports (US Form 10-K, Hong Kong annual reports with
  consolidated financial statements); scanned/image-only PDFs are rejected with
  an explicit `ocr_required` status.
- Excel workbooks (`.xlsx` / `.xlsm`, one statement per worksheet).
- CSV statement tables (UTF-8 or GB18030; comma, semicolon or tab delimited).
- JSON: row-based statement tables or a pre-normalized payload.

Supported languages: English, Traditional Chinese, Simplified Chinese.
Supported accounting standards (identified only from document disclosures):
US GAAP, HKFRS, IFRS, CAS (baseline).

## When to use this skill

Use it when the user asks to:

- extract financial data from a 10-K, annual report or financial statements
  (PDF/XLSX/CSV/JSON), including Hong Kong issuers reporting in HKD, RMB or USD;
- compute profitability (gross, operating, net margin, ROA, ROE, DuPont),
  liquidity (current, quick, cash ratio), solvency/leverage (debt-to-equity,
  debt-to-assets, equity multiplier, interest coverage), cash flow (free cash
  flow, OCF/FCF margins, cash conversion, capex ratios) or efficiency (asset,
  receivables, inventory turnover) metrics;
- run multi-year growth, margin-change, common-size, horizontal, CAGR or
  DuPont trend analysis;
- verify balance sheet, gross profit and cash flow reconciliation identities
  and detect missing fields or inconsistent periods/currencies/units;
- produce a structured JSON analysis or a Markdown financial analysis report
  with page-level provenance and deterministic financial signals.

Do **not** use it to fetch live market data, compare stocks side by side
(Stock Comparison), write investment advice (Financial Research Assistant),
perform currency conversion, or make unsupported claims about fraud or
insolvency.

## Workflow

1. **Identify the deliverable.** Decide whether the user needs structured JSON
   (further analysis, downstream Skills) or the Markdown report. If the user
   mentions a specific company/ticker/market that is not in the document,
   pass it explicitly (`--company`, `--ticker`, `--market`, `--currency`);
   never infer a ticker from a file name.
2. **Run the analyzer deterministically.** Prefer the CLI for one-off files
   and the Python API when composing several analyses. Use
   `--format json` for machine-readable output and `--format markdown` for the
   report. Run `--output` to save a file.
3. **Check status and warnings.** On success inspect `validation.summary`
   (`fail` must be investigated, never hidden), `warnings`, `missing_data` and
   `company.accounting_standard_evidence`. If `ocr_required` or
   `no_statements_found` is returned, report it to the user instead of
   guessing values.
4. **Use the result.** Quote normalized values and ratios from the JSON,
   cite `provenance` pages/sheets, distinguish `extracted` from `derived`
   fields, and treat `observations` as deterministic signals (not verdicts).
   Use `narrative_sections` page ranges as pointers for reading MD&A or notes.
5. **Explain, do not recompute by hand.** Ratios and trends come from the
   engine (which reuses the Financial Calculator Skill). The assistant explains
   the findings, assumptions and limitations in natural language.

## Running the analyzer

### Command line

```bash
# Structured JSON to stdout
python skills/financial-statement-analyzer/scripts/analyze.py \
  --input annual_report.pdf --ticker 0700.HK

# Markdown report to a file
python skills/financial-statement-analyzer/scripts/analyze.py \
  --input annual_report.pdf --format markdown --output report.md

# Excel / CSV / JSON inputs
python skills/financial-statement-analyzer/scripts/analyze.py \
  --input statements.xlsx --company "Example Inc." --market US --format json

# Explicit currency override (used only when the document does not state it)
python skills/financial-statement-analyzer/scripts/analyze.py \
  --input 利润表.csv --currency CNY --company "示例公司"

# Explicit ending-balance ratio convention (default is average balances)
python skills/financial-statement-analyzer/scripts/analyze.py \
  --input annual_report.pdf --balance-basis ending
```

Exit codes: `0` success, `1` analysis/validation/unsupported-document error
(printed as `{"ok": false, "error": {"type", "code", "message", "hint"}}`),
`2` command-line usage error. With `--output`, success prints
`{"ok": true, "format": ..., "output": ...}`.

### Python API

```python
from financial_statement_analyzer import FinancialStatementAnalyzer

analyzer = FinancialStatementAnalyzer()
result = analyzer.analyze("annual_report.pdf", ticker="0700.HK")
print(result["company"]["accounting_standard"], result["company"]["reporting_currency"])
print(result["ratios"]["FY2025"]["profitability"]["gross_margin"]["value"])
markdown = analyzer.analyze_to_markdown(result)
```

The package can be imported directly (`scripts` on `PYTHONPATH`) and works
without an LLM. Errors: `UnsupportedDocumentError` (`ocr_required`,
`unsupported_format`), `DocumentParseError` (`file_not_found`,
`pdf_read_error`, `period_detection_failed`, ...), `InputValidationError`
(`invalid_argument`, `invalid_json_input`), `FinancialStatementAnalyzerError`
(`no_statements_found`, ...).

### Machine-readable catalog

`financial_statement_analyzer.get_capabilities()`, `describe_fields()` and
`list_ratios()` expose supported formats, standards, canonical fields and
ratio metadata for downstream Skills (Stock Comparison, Financial Research
Assistant) without running an analysis.

## Input formats

| Format | Details |
|---|---|
| PDF | Text-based PDFs parsed with pypdf; statement pages located from titles and confirmed by numeric density; continuation pages grouped (up to 12 following pages, with a truncation warning if more remain); wrapped labels re-joined; note-reference columns stripped; multi-page tables supported. Consolidated titles are preferred over unqualified/parent-only candidates; statement scope is recorded and ambiguous scope warns. Image-only scans, and mostly scanned PDFs with only a text cover page, raise `ocr_required`. |
| XLSX | Standard-library OOXML reader; one statement per worksheet; title/sheet name identifies the statement; period columns from a header row containing years; a "Note" column is ignored. Legacy `.xls` is unsupported (convert to `.xlsx`/CSV). |
| CSV | UTF-8 (or GB18030) text; first rows carry title, unit and period header; parenthesized negatives, thousands separators, dashes and blanks are parsed; quote labels containing commas. |
| JSON | (a) Row-based: `{"statement": "income_statement", "currency": "USD", "unit": "thousands", "periods": [2025, 2024], "rows": [{"label": "Revenue", "values": [1000, 800]}]}` or `{"tables": [...]}`; (b) pre-normalized `{"company": ..., "periods": [...], "statements": {"<type>": {"fields": {"<field>": {"values": {"FY2025": 1000}}}}}}`. |

Accounting-standard identification uses only disclosure wording in the
document (for example "accounting principles generally accepted in the United
States", "IFRS Accounting Standards", "HKFRS", "企业会计准则"); listing market
and ticker are never used for this decision. Periods are canonicalized
latest-first regardless of source column order; consolidated statements are
preferred over unqualified/parent-only candidates, with scope recorded per
statement and warnings when scope is ambiguous. Abbreviated statements repeated
inside MD&A are ignored when the primary consolidated statements are present.

Sign conventions: expenses are positive magnitudes; `income_tax_expense` is
standardized as positive = tax expense, negative = tax benefit across US GAAP
and IFRS/HKFRS (parenthesized IFRS expenses become positive); reported raw and
pre-normalization values remain in provenance. Duplicate rows in aggregated
fields are not double-counted. Derived `total_debt` marks missing components
as incomplete with a warning; derived `operating_expenses` includes
`other_operating_expenses` and prefers a directly reported total.

## Output contract

JSON result top-level keys: `schema_version`, `status`, `generated_at`,
`document`, `company`, `periods`, `statements` (per statement: `located`,
`scope`, `periods`, `currency`, `reporting_unit`, `unit_scale`, `source_pages`,
`source_sheets`, `fields`, `unmapped_row_count`, `unmapped_labels`,
`warnings`), `ratios`, `trends`, `observations`, `validation`
(`checks` + `summary`), `missing_data`, `narrative_sections` (heading, page
ranges and a short excerpt for context), `warnings`, `limitations`.

Every field entry has `label`, `status` (`extracted` / `derived` / `provided`),
`kind` (`flow` / `stock` / `per_share`), `unit` (`currency` or
`currency per share`), `values` keyed by period id and `provenance` keyed by
period id. Each provenance record contains `status`, `mapping_method` (for
both extracted and derived records), and `sources` (list of `page` or `sheet`,
`raw_label`, `raw_value`, `reported_value`, `raw_unit`, `unit_scale`,
`value_before_scaling`, `sign_adjusted`, `note_ref`). Derived fields
additionally record `formula`, `input_fields`, `inputs` and the underlying
sources. Values are normalized to currency units
(`reported value x unit_scale`), except per-share fields which stay in currency
per share. Ratios are decimal fractions (0.40 = 40%) or currency amounts for
cash flow metrics; every entry is either `status: "computed"` with `value`,
`formula`, `inputs`, `calculator`, `periods_used`, `basis` and `convention`, or
`status: "skipped"` with a `reason`. Missing values are never shown as zero.

The Markdown report follows `assets/report_template.md` and
`references/output_format.md` with exactly ten sections: Company Overview,
Financial Data Summary, Profitability Analysis, Liquidity Analysis, Solvency
and Leverage Analysis, Cash Flow Analysis, Historical Trend Analysis, Key
Financial Strengths, Potential Financial Risks, Data Limitations and Sources.

## Validation and data provenance

Deterministic checks (with tolerances of max(2 reporting units, 0.1%)):

- Balance sheet identity: Total assets = Total liabilities + Total equity.
- Gross profit identity: Gross profit = Revenue - Cost of revenue.
- Cash flow reconciliation: net change = CFO + CFI + CFF (accepting either
  FX-inclusive or FX-separate conventions).
- Cash roll-forward: beginning cash + net change (+ FX) = ending cash.
- Consistency: statement coverage, currency consistency, unit consistency,
  unit detection and period alignment.

Rules that must not be broken:

- Never fabricate or default missing values; skipped ratios always carry a reason.
- Never treat similar labels as equivalent (`Net income` vs `Profit for the
  year` vs `Profit attributable to owners` vs `Total comprehensive income`;
  `Total liabilities` vs `Total liabilities and stockholders' equity`).
- Periods are canonicalized latest-first and compared only when the same
  period type and consecutive fiscal years hold; multi-year gaps and mixed
  period types are `not_comparable`, never year-over-year.
- Average-balance ratios require a valid prior comparable balance and are
  skipped when it is unavailable; ending balances are used only when the caller
  explicitly requests `balance_basis="ending"` / `--balance-basis ending`.
- ROE prefers parent-attributable profit and parent-attributable average
  equity; consolidated fallback uses consolidated net income and average total
  equity (including NCI) and is recorded in `basis`/`convention`. ROA uses
  consolidated net income and average total assets (including NCI).
- Currency overrides may only fill missing currencies or match detected
  currency; conflicts raise `currency_override_conflict` (no implicit FX).
- Preserve the original label, raw value, reported value, raw unit and
  page/sheet in provenance.
- Validation never modifies extracted data; failures are returned as structured
  records.
- Finance costs may proxy interest expense; capex is cash purchases of PP&E;
  lease liabilities are excluded from total debt; ratio conventions are recorded.

## Accounting standards

- **US GAAP** (`us_gaap`): function-of-expense presentation, signed income tax
  (negative = benefit), stockholders' equity may be a deficit.
- **HKFRS / IFRS** (`hkfrs_ifrs`): expenses by nature, finance costs as the
  interest expense proxy, profit for the year with attribution,
  parenthesized expenses normalized to positive magnitudes.
- **CAS** (`cas`): documented baseline for common Chinese line items
  (营业收入, 营业成本, 营业利润, 利润总额, 净利润, 归属于母公司所有者的净利润,
  经营活动产生的现金流量净额, ...); 万元 units are not auto-scaled.
- Standards are not converted into one another; field mapping is a
  presentation normalization, not a measurement equivalence claim.

## References

- `references/financial_schema.md` - canonical result schema, field, value and provenance model.
- `references/accounting_conventions.md` - signs, units, currencies, periods, section context, standard adapters, dash/blank rules.
- `references/field_mappings.md` - documented alias registry (English, Traditional Chinese, Simplified Chinese).
- `references/analysis_methods.md` - ratio, cash flow, trend and observation definitions and conventions.
- `references/output_format.md` - JSON and Markdown output layout.
- `assets/report_template.md` - Markdown report template.

## Limitations

- Only the primary consolidated financial statements are parsed; notes and MD&A
  are located for context only and never used to adjust values.
- No foreign-exchange conversion; no inflation adjustment; no industry benchmarks
  or composite health score. A conflicting currency override is rejected.
- ROA/ROE/DuPont/turnover use average balances requiring the immediately
  preceding fiscal-year balance of the same period type; those ratios are
  skipped for the earliest period or when the prior balance is unavailable.
  Ending-balance ratios require the explicit `--balance-basis ending` option.
- ROE uses the parent-attributable basis when both parent profit and parent
  equity are available; otherwise it uses consolidated net income and total
  equity (including NCI). ROA is consolidated. Both record their basis.
- Scanned/image-only PDFs and mostly scanned PDFs without a reliable multi-page
  text layer require OCR; legacy `.xls` is unsupported.
- PDF continuation grouping is capped at 12 pages after the confirmed page; if
  more continuation pages remain, a truncation warning is emitted.
- `quick_ratio` is skipped when inventory is unavailable (inventory is not
  assumed zero); `cash_conversion` requires positive net income.
- `total_debt` derived from only one reported component is marked `incomplete`
  with a warning (missing component excluded, not measured as zero);
  `operating_expenses` derivation includes `other_operating_expenses` and
  prefers a reported total.
- Observations are deterministic signals based on reported figures, not
  predictions, allegations of fraud or conclusions of insolvency. Neutral
  observations are included in the Markdown report.
- CAS support is a testable baseline, not complete coverage of every CAS
  presentation difference.
