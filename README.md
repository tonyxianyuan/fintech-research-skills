# FinTech Research Skills

A modular, offline-first financial research toolkit built with reusable AI
Skills and Python.

Skill contracts: [`skills/*/SKILL.md`](skills/) |
Architecture: [`docs/architecture_overview.md`](docs/architecture_overview.md) |
Contributing: [`CONTRIBUTING.md`](CONTRIBUTING.md) |
Data licensing: [`DATA_LICENSE.md`](DATA_LICENSE.md)

## 1. Project Overview

FinTech Research Skills provides four reusable AI Skills for financial
research:

1. **Financial Calculator** - deterministic financial calculations.
2. **Financial Statement Analyzer** - extraction, normalization, validation
   and analysis of financial statements and annual reports.
3. **Stock Comparison** - fundamental, valuation, historical performance and
   risk comparison of US-listed and Hong Kong-listed companies.
4. **Financial Research Assistant** - offline task orchestration, evidence
   tracking, result validation and report generation over the other Skills.

The project separates interpretation from computation:

- **The LLM (host assistant)** interprets natural language requests, selects a
  Skill or builds a research plan, helps obtain explicit inputs, and explains
  validated results.
- **Python** performs numerical calculations, parsing, normalization, input
  validation, financial analysis, workflow execution and evidence tracking.

The Python packages contain no LLM logic and require no LLM API. They do not
make network requests, fetch market data or download financial reports. All
runtime code is offline and uses user-supplied data.

## 2. Key Features

- **56 registered financial calculations** across time value of money,
  corporate finance, investment valuation, bond valuation (coupon-date and
  settlement-date models), financial ratios, and portfolio and risk.
- **Financial statement analysis** from text-based PDF, Excel (`.xlsx` /
  `.xlsm`), CSV/TSV and JSON inputs, in English, Traditional Chinese and
  Simplified Chinese, with US GAAP, HKFRS, IFRS and a CAS baseline.
- **Per-value provenance** for extracted statement figures: page or sheet,
  raw label and value, mapping method, sign adjustment and derived-field
  inputs, plus accounting-identity validation.
- **Multi-company comparison** with 35 registered metrics for fundamentals,
  valuation, historical performance and risk, using explicit FX records and
  user-supplied market snapshots and price histories.
- **Evidence-grounded research reports**: a deterministic research plan
  pipeline with an Evidence Registry (`EV###` records), verified findings
  (`F###`), JSON output and Markdown report templates.
- **Explicit non-computed statuses** (`skipped`, `incomplete`,
  `not_comparable`, `invalid_input`) with reasons instead of silent defaults or
  fabricated values.
- **Synthetic examples and tests** for reproducible local execution without
  third-party financial datasets.

## 3. Architecture

The repository contains four ordinary Python packages under
`skills/<skill>/scripts/`. Reuse between Skills is direct Python reuse of
public APIs through thin adapters. There is no native Skill-to-Skill
invocation protocol, and no Skill copies formulas, parsers or normalization
rules from another.

| Layer | Responsibility |
|---|---|
| Host LLM / assistant | Interpret the request, choose a Skill or research plan, collect explicit inputs, explain validated output |
| Skill documentation (`SKILL.md`, `references/`) | Define when and how the assistant invokes each Skill, input/output contracts and limitations |
| Python Skill packages | Validation, calculations, parsing, normalization, analysis, evidence tracking and report rendering |

```mermaid
flowchart TD
    FRA["Financial Research Assistant"]
    SC["Stock Comparison"]
    FSA["Financial Statement Analyzer"]
    CALC["Financial Calculator"]

    FRA -->|"CalculatorAdapter"| CALC
    FRA -->|"ComparisonAdapter"| SC
    FRA -->|"StatementAdapter -> FinancialAdapter"| SC
    SC -->|"FinancialAdapter"| FSA
    SC -->|"CalculatorAdapter"| CALC
    FSA -->|"analysis/calculator_adapter.py"| CALC
```

Key relationships:

- **Financial Calculator** is the bottom layer. It depends only on the Python
  standard library and has no internal Skill dependencies.
- **Financial Statement Analyzer** reuses the Financial Calculator for
  registered ratios through `analysis/calculator_adapter.py`.
- **Stock Comparison** reuses the Financial Statement Analyzer for statement
  extraction, normalization, validation, ratios and trends, and the Financial
  Calculator for registered metrics and risk statistics.
- **Financial Research Assistant** calls the public Python APIs of the
  Financial Calculator and Stock Comparison, and reaches the Financial
  Statement Analyzer through Stock Comparison's public `FinancialAdapter`.

See [`docs/architecture_overview.md`](docs/architecture_overview.md) for
execution flows, contracts and extension points.

## 4. Skills Overview

| Skill | Main responsibility | CLI entry point | Full contract |
|---|---|---|---|
| Financial Calculator | Deterministic, auditable calculations from explicit inputs | `skills/financial-calculator/scripts/calculate.py` | [`SKILL.md`](skills/financial-calculator/SKILL.md) |
| Financial Statement Analyzer | Extract, normalize, validate and analyze financial statements and annual reports | `skills/financial-statement-analyzer/scripts/analyze.py` | [`SKILL.md`](skills/financial-statement-analyzer/SKILL.md) |
| Stock Comparison | Compare fundamentals, valuation, historical performance and risk for two or more companies | `skills/stock-comparison/scripts/compare.py` | [`SKILL.md`](skills/stock-comparison/SKILL.md) |
| Financial Research Assistant | Plan and execute research workflows, record evidence, verify results and build reports | `skills/financial-research-assistant/scripts/research.py` | [`SKILL.md`](skills/financial-research-assistant/SKILL.md) |

**Financial Calculator** - 56 calculations grouped into time value of money,
corporate finance, investment valuation, bond valuation, financial ratios, and
portfolio and risk. Every calculation returns a JSON envelope with inputs,
result, units, formula and assumptions. Rates are decimal by default (8% is
`0.08`) and are converted to decimals only when `rate_unit="percent"` is
explicitly requested. See
[`references/conventions.md`](skills/financial-calculator/references/conventions.md)
and [`references/formulas.md`](skills/financial-calculator/references/formulas.md).

**Financial Statement Analyzer** - locates the primary income statement,
balance sheet and cash flow statement; detects the accounting standard from
document disclosures; normalizes labels, signs, units, currencies and periods;
checks accounting identities; computes ratios, trends and deterministic
observations; and emits JSON or a 10-section Markdown report. See
[`references/financial_schema.md`](skills/financial-statement-analyzer/references/financial_schema.md)
and
[`references/accounting_conventions.md`](skills/financial-statement-analyzer/references/accounting_conventions.md).

**Stock Comparison** - operates in `fundamentals`, `historical_performance`
or `auto` mode over two or more companies. Every metric has a status and a
reason when not computed. It produces JSON and a 12-section Markdown report
with explicit currency, period, accounting-basis and licensing notes. See
[`references/data_schema.md`](skills/stock-comparison/references/data_schema.md)
and
[`references/valuation_conventions.md`](skills/stock-comparison/references/valuation_conventions.md).

**Financial Research Assistant** - supports five task types
(`financial_calculation`, `company_analysis`, `company_comparison`,
`historical_performance`, `comprehensive_research`) through five registered
capabilities. It validates a JSON research plan, executes deterministic steps,
records evidence, verifies findings against that evidence, and renders strict
JSON or a recommended 15-section Markdown report. See
[`references/task_types.md`](skills/financial-research-assistant/references/task_types.md)
and
[`references/orchestration.md`](skills/financial-research-assistant/references/orchestration.md).

## 5. Quick Start

Requirements:

- Python 3.10 or newer. This release review ran on Python 3.13.14; Python
  3.10 to 3.12 interpreters were not available in that environment.
- Git.

Runtime dependency: `pypdf>=5.0` (PDF text extraction only). Test dependency:
`pytest>=7.0`. Both are listed in `requirements.txt`.

### Windows PowerShell

```powershell
git clone https://github.com/tonyxianyuan/fintech-research-skills.git
cd fintech-research-skills
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pytest
python examples\demo.py
```

### Linux / macOS

```bash
git clone https://github.com/tonyxianyuan/fintech-research-skills.git
cd fintech-research-skills
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest
python examples/demo.py
```

The packages are not installed as a Python distribution. For direct Python
use, add the relevant `skills/<skill>/scripts/` directory to `sys.path`.
`pytest.ini` already adds all four `scripts/` directories for the test suite.

The first example prints JSON results from the Financial Calculator Python
API, including NPV and IRR for `[-100, 60, 60]`, an ambiguous IRR example,
WACC, bond pricing, MIRR and batch ratios.

## 6. Usage Examples

All bundled example datasets are synthetic and do not represent real
companies, prices or financial statements.

### Example 1: Financial Calculator (WACC)

Required inputs: no files; explicit numeric parameters supplied in the
request.

```bash
python skills/financial-calculator/scripts/calculate.py --input '{"calculation": "wacc", "inputs": {"equity_value": 600, "debt_value": 400, "cost_of_equity": 0.12, "cost_of_debt": 0.08, "tax_rate": 0.30}}'
```

Verified output: a JSON envelope with `ok: true`, `calculation: "wacc"`,
`result.wacc: 0.0944`, `result.equity_weight: 0.6`,
`result.debt_weight: 0.4`, `result.after_tax_cost_of_debt: 0.056`
(floating-point representation `0.055999999999999994`), plus `units`,
`formula` and `assumptions`.

Explanation: with 60% equity at 12% and 40% pre-tax debt at 8%, the after-tax
cost of debt is `0.08 * (1 - 0.30) = 0.056`, and
`WACC = 0.6 * 0.12 + 0.4 * 0.056 = 0.0944` (9.44%).

Python API equivalent:

```python
import sys
sys.path.insert(0, "skills/financial-calculator/scripts")
from financial_calculator import Calculator

print(Calculator.value("wacc", {
    "equity_value": 600, "debt_value": 400,
    "cost_of_equity": 0.12, "cost_of_debt": 0.08, "tax_rate": 0.30,
}))
```

### Example 2: Financial Statement Analyzer

Required input: `examples/stock-comparison/aaa_financials.json`, a bundled
synthetic normalized financial statement payload for "Alpha Demo Inc."
(US GAAP, USD, FY2025 and FY2024).

```bash
python skills/financial-statement-analyzer/scripts/analyze.py --input examples/stock-comparison/aaa_financials.json --ticker AAA --market US --format markdown --output fsa_report.md
```

Verified output: exit code `0` and a JSON status line
`{"ok": true, "format": "markdown", "output": "fsa_report.md"}`. The written
report contains the 10-section Markdown analysis template. Without
`--output`, the command prints the report (or JSON with the default
`--format json`) to stdout.

With the default JSON format, the verified result includes
`company.accounting_standard: "US GAAP"`, `company.reporting_currency: "USD"`,
periods `FY2025` and `FY2024`, `ratios.FY2025.profitability.gross_margin.value`
of `0.4` for the synthetic revenue of 1,000 and cost of goods sold of 600, and
a validation summary of 12 passed, 0 failed, 1 warning and 0 skipped checks
(out of 13).

### Example 3: Financial Research Assistant (end-to-end)

Required inputs: the research plan
`examples/financial-research-assistant/comprehensive_research.json` and the
synthetic files it references under
`examples/financial-research-assistant/data/`: normalized financial
statements, market snapshots, price histories, a benchmark series and one
explicit HKD/USD FX record for two synthetic companies (`AAA` and `0700.HK`).

```bash
python skills/financial-research-assistant/scripts/research.py --config examples/financial-research-assistant/comprehensive_research.json --format markdown --output research_report.md
```

Verified output: exit code `0` and a JSON status line reporting
`"status": "completed"`, `"format": "markdown"`, `"output"` set to the
resolved output path and `"missing_inputs": []`. The generated Markdown report
contains 15 sections.

Running the same plan with `--format json` produces the full structured
result. On the bundled synthetic data it reports:
`completed_modules: ["financial_analysis", "valuation_analysis",
"historical_performance", "risk_analysis"]`, 71 evidence records, 39 findings
and `verification.valid: true`. Every quantitative finding links to evidence
records with matching values.

Other bundled plans in `examples/financial-research-assistant/`:
`calculation_wacc.json`, `company_analysis.json`, `company_comparison.json`
and `historical_performance.json`.

## 7. Data Requirements

The project does not automatically download stock prices, financial reports,
benchmarks or exchange rates. It uses no external financial APIs. Users must
provide their own local data. The Python analysis engine runs entirely
offline.

### Supported input formats

| Format | Details |
|---|---|
| PDF | Text-based annual reports and 10-K filings. Requires `pypdf`. Scanned or image-only PDFs are rejected with `ocr_required` rather than OCR-processed. |
| Excel | `.xlsx` and `.xlsm`, parsed with a standard-library OOXML reader (one statement per worksheet). Legacy `.xls` is not supported. |
| CSV / TSV | Financial statement tables and market data, UTF-8 or GB18030; comma, semicolon or tab delimited. |
| JSON | Row-based statement tables, pre-normalized financial payloads, market snapshots, price histories, and research plans. |

### Data required by each Skill

| Skill | Required | Optional | Not used / not fetched |
|---|---|---|---|
| Financial Calculator | Explicit calculation inputs supplied by the user or assistant | Rate unit, compounding frequency and model options | Market data, FX rates, financial reports |
| Financial Statement Analyzer | One financial statement file per analysis | Company name, ticker, market, currency override, balance basis | Market prices, snapshots, FX conversion |
| Stock Comparison | Financial reports for fundamentals and valuation; market snapshots for valuation; price histories for historical performance and risk | Benchmarks, `risk_free_rate`, explicit FX records, forward EPS forecast, licensing metadata | Live prices, filings, automatic FX |
| Financial Research Assistant | A JSON research plan plus the local files required by the selected task and modules | Benchmarks, risk-free rate, FX records, licensing metadata, analysis flags, output format | Live prices, filings, forecasts, automatic FX |

Financial statements are not required for price-only historical performance
analysis, and price histories are not required for fundamental analysis alone.
The Sharpe ratio requires a user-supplied risk-free rate; beta and correlation
require a supplied benchmark price series; cross-currency valuation requires
explicit FX records.

### Providing your own data

1. Store your files locally, for example under a `data/` directory at the
   repository root. `/data/` is git-ignored so local datasets are not
   committed by accident.
2. Pass file paths explicitly: `--input` for the Analyzer, `financial_data`
   and `market_data` in a Stock Comparison config, or `financial_report` /
   `market_data` in a Financial Research Assistant plan.
3. For Stock Comparison configs, relative paths resolve against the config
   file's directory. For Financial Research Assistant plans, relative paths
   resolve against the plan file's directory and must stay inside that
   directory tree.
4. Follow the schemas and conventions in each Skill's `references/` directory
   (for example `skills/stock-comparison/references/data_schema.md`).

### Data conventions

- **Currency**: Statement amounts stay in their reporting currency. There is
  no automatic currency conversion. Cross-currency comparisons require
  explicit `comparison_currency` and user-supplied FX records with source,
  target, rate, date and source note. Conflicting currency overrides are
  rejected.
- **Reporting periods**: Periods are canonicalized latest-first regardless of
  source column order. Year-over-year comparisons require the same period type
  and consecutive fiscal years. Stock Comparison aligns companies by period
  ID; mismatched periods become `not_comparable`. Flow-based valuation
  multiples are annual-period only; there is no TTM construction or interim
  annualization.
- **Financial units**: Reporting units (thousands, millions, etc.) are
  detected from statement headers and scaled consistently. Per-share values
  are not scaled. The CAS adapter does not auto-scale ten-thousand ("wan")
  units.
- **Accounting standards**: US GAAP, HKFRS, IFRS and a CAS baseline are
  detected from document disclosures, not from ticker or exchange. Standards
  are not converted into one another; differing standards and accounting
  bases are flagged.
- **Historical prices**: Close prices are used by default (price returns,
  dividends excluded). Adjusted close is used only when explicitly requested
  (`use_adjusted_close`). Missing prices are omitted without forward-filling.
  Duplicate conflicting dates, non-positive prices and invalid dates mark the
  series `invalid_input`. Different US and Hong Kong trading calendars are
  handled by common-date intersection. Returns are computed in local trading
  currency; FX effects are not removed.
- **Missing data**: Missing or unavailable inputs produce explicit `skipped`,
  `incomplete`, `not_comparable` or `invalid_input` statuses with reasons.
  Values are never invented or silently defaulted.

## 8. Technical Design

Key engineering principles:

- **Modular Skills**: each Skill is self-contained under `skills/<skill>/`
  with a `SKILL.md` contract, `references/` documentation, a CLI entry point
  and an importable package.
- **Reusable public Python APIs**: downstream Skills call upstream public
  classes and functions through adapters instead of duplicating logic.
- **Deterministic calculations**: the same inputs and options produce the same
  results; no randomness, network calls or hidden model behavior.
- **Structured JSON interfaces**: JSON-compatible results only; Financial
  Calculator uses a standard result envelope (`calculation`, `inputs`,
  `result`, `units`, `formula`, `assumptions`); other Skills return versioned
  result objects with `schema_version`.
- **Input validation**: types, ranges, units, currencies, periods and file
  paths are validated, with typed structured errors and documented CLI exit
  codes.
- **Provenance and evidence**: extracted statement values keep source page or
  sheet, raw label and value, mapping method and sign handling; the Financial
  Research Assistant links findings to `EV###` evidence records.
- **Offline execution**: no network access, market-data APIs, scraping or LLM
  calls inside the Python packages.

### Financial Research Assistant workflow

The assistant is deterministic and evidence-driven:

```
Research plan
  -> Planner       validate JSON safety, task type, fields, paths, inputs and compile steps
  -> Executor      run registered capabilities through adapters; record evidence and findings
  -> Validator     verify result structure, evidence IDs, finding references and value matching
  -> Report Builder render JSON or a verified Markdown report
```

The **Evidence Registry** is populated during execution and verified before
report rendering:

- `EV###` evidence records capture company, metric, value, unit, currency,
  period, status, reason, formula, method, calculator, inputs, assumptions,
  limitations and source provenance.
- `F###` findings reference existing evidence. Structured value references
  must match recorded evidence values; comparative findings must cover every
  compared company for the metric.
- Incomplete, skipped or not-comparable evidence only produces limited
  findings. Hypotheses must be explicitly labelled `type=hypothesis` and
  `status=hypothesis`.
- `verify_result()` rejects `NaN`/`Infinity`, broken references and coverage
  violations. JSON and Markdown report builders raise
  `ReportVerificationError` when verification fails.

Plan security: unknown fields, unsupported task or analysis types, non-finite
numbers, callables, modules, expressions and shell commands are rejected.
Local paths must use supported extensions and resolve inside `base_dir` (the
plan file's directory for the CLI). CLI exit codes for `research.py`: `0`
completed, `3` partial, `2` needs_input, `1` failed or invalid configuration.

## 9. Testing and Validation

The test suite uses `pytest`:

```bash
python -m pytest
```

Latest verified run during this release review (2026-12-20, Python 3.13.14,
pytest 9.2.0):

| Collected | Passed | Failed | Skipped |
|---|---|---|---|
| 766 | 711 | 0 | 55 |

Test counts change as the project evolves; run `python -m pytest` for the
current authoritative result. The 55 skipped tests are the optional
real-report integration tests, which are skipped unless local third-party
fixtures are supplied.

Test layout:

| Location | Scope |
|---|---|
| `tests/test_*.py` | Financial Calculator unit, reference-value, solver, CLI and Skill-structure tests |
| `tests/fsa/` | Financial Statement Analyzer parser, normalization, validation, analysis and CLI tests using synthetic data |
| `tests/sc/` | Stock Comparison loaders, normalization, fundamentals, valuation, performance, risk, reporting, CLI and audit-regression tests using synthetic data |
| `tests/fra/` | Financial Research Assistant task types, validation, evidence, reporting, offline execution and release-remediation tests using synthetic data |
| `tests/integration/` | Optional local tests against four real annual reports, skipped by default |

The test suite covers textbook and independent reference values, boundary
cases (zero rates, singular covariance matrices, zero-variance portfolios,
multiple IRR roots), invalid inputs, numerical cross-checks (for example NPV at
IRR equals zero and price at YTM equals market price), accounting identities,
status and provenance contracts, JSON safety, CLI contracts and Skill
structure documentation.

The public test suite uses synthetic data only. The optional local integration
suite (`tests/integration/`) can validate against locally supplied copies of
four real reports (Guardant Health, Tempus AI, Tencent Holdings and Xiaomi
Corporation) and local golden files, using SHA-256 checksums and an explicit
`--run-real-reports` flag. Those reports and golden files are not distributed
with this repository, so those tests were not run during this review.

## 10. Known Limitations

Financial Calculator:

- No market-data access, currency conversion, inflation modelling or tax
  modelling beyond the WACC tax shield. Missing inputs are errors, not
  estimates.
- Bond models are option-free, single-currency and fixed-coupon. They do not
  cover credit spreads, embedded options, ex-dividend periods, settlement lag,
  business-day adjustment, 30E/360 or ISDA actual/actual conventions.
- Exact IRR root isolation for non-conventional cash flows is limited to 400
  periods (conventional cash flows have no degree limit). Near-multiple roots
  are flagged `ill_conditioned`; `mirr` is the stable alternative.
- DCF and DDM use annual cash flows with optional `mid_year_convention`; no
  quarterly or monthly DCF model is provided.
- `cost_of_equity` supports CAPM, dividend growth and bond yield plus risk
  premium only; no multi-factor models.

Financial Statement Analyzer:

- Only the primary financial statements are parsed; notes are not used to
  adjust values. No FX conversion, inflation adjustment, industry benchmarks
  or composite health score is produced.
- Scanned or image-only PDFs require OCR before analysis; legacy `.xls` files
  must be converted to `.xlsx` or CSV.
- Average-balance ratios (ROA, ROE, DuPont, turnover) are skipped when the
  prior comparable balance is unavailable; ending balances require
  `--balance-basis ending`.
- `quick_ratio` is skipped when inventory is unavailable; `cash_conversion`
  requires positive net income; lease liabilities are excluded from
  `total_debt`; a partially derived `total_debt` is marked incomplete.
- CAS support is a documented baseline for common line items, not full
  coverage of every CAS presentation difference; ten-thousand units are not
  auto-scaled.
- Observations are deterministic signals from reported figures, not
  predictions, fraud allegations or insolvency conclusions.

Stock Comparison:

- Offline only: snapshots, price histories, benchmarks, forecasts and FX rates
  are user-supplied and are not reconciled with live market data or filings.
- Fundamental comparisons require aligned period IDs. Mismatched periods,
  differing accounting bases or standards, and missing FX produce
  `not_comparable` or `incomplete` rows; no accounting-standard conversion is
  performed.
- No diluted EPS, share-class aggregation, lease-liability adjustment or
  non-controlling-interest adjustment. Enterprise value is incomplete when
  debt or cash is missing or partially derived; partial-debt leverage metrics
  are marked incomplete with a provisional value only.
- Valuation mixes snapshot prices and share counts with reporting-period
  statement values; differing observation dates are flagged. Flow-based
  multiples are annual-period only, with no TTM construction or interim
  annualization.
- Historical returns use local trading currencies and close prices by default
  (adjusted close is opt-in). Cross-currency returns are not translated, and
  correlation/beta use local-currency simple returns on common dates.

Financial Research Assistant:

- Offline orchestration only; it does not replace the assumptions or
  limitations of the underlying Skills.
- Single-company analysis is limited to financial statement categories.
  Valuation and historical performance require two or more companies because
  Stock Comparison requires at least two.
- One registered Financial Calculator calculation runs per
  `financial_calculation` plan.
- Findings are deterministic, evidence-backed statements and factual relative
  observations, not forecasts, ratings or investment advice. Hypotheses must
  be explicitly labelled.
- Markdown verification checks structured evidence, references, values,
  coverage and statuses; it does not validate unrestricted natural language
  written by an external assistant.

## 11. Project Structure

```
.
|-- README.md
|-- LICENSE                          # MIT License for original project code
|-- DATA_LICENSE.md                  # third-party data and output boundaries
|-- CONTRIBUTING.md
|-- PUBLICATION_MANIFEST.md          # release inclusion/exclusion notes
|-- requirements.txt                 # pypdf (runtime) and pytest (test)
|-- pytest.ini                       # test paths and Skill pythonpath entries
|-- docs/
|   `-- architecture_overview.md     # Skill dependencies, flows and extension points
|-- skills/
|   |-- financial-calculator/
|   |   |-- SKILL.md
|   |   |-- references/              # conventions, formulas, ratio definitions
|   |   `-- scripts/
|   |       |-- calculate.py         # JSON-in / JSON-out CLI
|   |       `-- financial_calculator/
|   |-- financial-statement-analyzer/
|   |   |-- SKILL.md
|   |   |-- agents/ui_metadata.yaml
|   |   |-- assets/report_template.md
|   |   |-- references/              # schema, accounting, mappings, methods, output
|   |   `-- scripts/
|   |       |-- analyze.py           # CLI: JSON or Markdown output
|   |       `-- financial_statement_analyzer/
|   |-- stock-comparison/
|   |   |-- SKILL.md
|   |   |-- agents/ui_metadata.yaml
|   |   |-- assets/comparison_report_template.md
|   |   |-- references/              # data schema, valuation, methods, data usage
|   |   `-- scripts/
|   |       |-- compare.py           # CLI: JSON or Markdown report
|   |       `-- stock_comparison/
|   `-- financial-research-assistant/
|       |-- SKILL.md
|       |-- agents/ui_metadata.yaml
|       |-- assets/research_report_template.md
|       |-- references/              # task types, schema, orchestration, evidence, reporting
|       `-- scripts/
|           |-- research.py          # CLI: JSON or Markdown research result
|           `-- financial_research_assistant/
|-- tests/
|   |-- test_*.py                    # Financial Calculator tests
|   |-- fsa/                         # Financial Statement Analyzer synthetic tests
|   |-- sc/                          # Stock Comparison synthetic tests
|   |-- fra/                         # Financial Research Assistant synthetic tests
|   |-- integration/                 # optional local real-report tests (skipped by default)
|   |-- fixtures/                    # local real PDFs are git-ignored; README tracked
|   `-- golden/                      # local real-company golden files, git-ignored
`-- examples/
    |-- demo.py                      # Python API demo
    |-- natural_language_requests.md # request -> calculation mapping
    |-- stock-comparison/            # synthetic company datasets and comparison config
    `-- financial-research-assistant/ # synthetic datasets and five research plans
```

## 12. Development Background

The repository was built in four implementation phases:

1. **Financial Calculator** - deterministic calculation core, registry and
   CLI, later extended with MIRR, date-based bond models and explicit
   mid-year convention support.
2. **Financial Statement Analyzer** - PDF/Excel/CSV/JSON parsing,
   normalization, accounting-standard adapters, validation and analysis.
3. **Stock Comparison** - offline multi-company fundamental, valuation,
   historical performance and risk comparison reusing Skills 1 and 2.
4. **Financial Research Assistant** - planning, execution, evidence tracking,
   validation and report generation over the three Skill APIs.

A subsequent financial-correctness audit hardened Stock Comparison valuation
period rules, incomplete-debt handling, currency caveats and provenance. The
current repository contains all four implemented Skills; the public examples
and tests use synthetic data only.

## 13. Contributing

Contributions are welcome. See [`CONTRIBUTING.md`](CONTRIBUTING.md) for
development setup, coding and documentation conventions, financial
correctness requirements, and rules for adding calculations or data sources.

Do not submit API credentials, private data, unlicensed market datasets,
copyrighted financial reports without permission, or real-company golden
datasets. Regression tests are expected for changes to calculations, parsers,
normalization rules and validation behavior.

## 14. License

Original project code, documentation, tests and synthetic examples are
licensed under the [MIT License](LICENSE) (Copyright (c) 2026 Xiangtong Yuan).

The MIT License does not cover third-party annual reports, filings, market
datasets, exchange rates, benchmarks, images or other third-party content.
See [`DATA_LICENSE.md`](DATA_LICENSE.md) for software scope, third-party data
boundaries, user responsibilities and research output considerations.
`pypdf` is installed separately under its own license.

## 15. Disclaimer

This project is intended for educational and research purposes. It does not
provide personalized investment, financial, legal or tax advice, and it does
not produce buy, sell or hold recommendations.

Financial calculations may contain errors, input data may be incomplete or
inaccurate, and historical performance does not guarantee or predict future
results. Users should verify important results independently and review the
data conventions and limitations in each Skill's documentation. The software
is provided "as is" without warranties of any kind, as stated in the MIT
License. This disclaimer does not replace correct calculations, appropriate
validation, or any licenses required for the data you use.
