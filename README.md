<div align="center">

**English** | [简体中文](README-ch-CN.md)

</div>

# FinTech Research Skills

A modular, offline-first financial research toolkit built with reusable AI Skills and Python.

**Quick Links:** [Skill Contracts](skills/) · [Architecture Overview](docs/architecture_overview.md) · [Contributing](CONTRIBUTING.md) · [Data Licensing](DATA_LICENSE.md)

---

## 1. Project Overview

**FinTech Research Skills** provides four reusable AI Skills designed for deterministic, auditable financial research:

1. **Financial Calculator** — Deterministic financial calculations with auditable outputs.
2. **Financial Statement Analyzer** — Extraction, normalization, validation, and analysis of financial statements and annual reports.
3. **Stock Comparison** — Fundamental, valuation, historical performance, and risk comparison across US-listed and Hong Kong-listed companies.
4. **Financial Research Assistant** — Offline workflow orchestration, evidence tracking, result verification, and report generation across the underlying Skills.

### Separation of Interpretation and Computation

This project strictly decouples natural language interpretation from numerical execution:

- **Host LLM (Assistant):** Interprets natural language requests, selects the appropriate Skill or constructs a research plan, gathers explicit user inputs, and explains validated outputs.
- **Python Engine:** Executes numerical computations, document parsing, data normalization, input validation, financial analysis, workflow orchestration, and evidence tracking.

The Python packages contain **no LLM logic** and require **no LLM API keys**. They make no network requests, do not fetch live market data, and do not download financial reports. All runtime code executes strictly offline using user-supplied local data.

---

## 2. Key Features

- **56 Registered Financial Calculations:** Covers time value of money, corporate finance, investment valuation, bond valuation (coupon-date and settlement-date models), financial ratios, and portfolio & risk analytics.
- **Multi-Format, Multi-Standard Statement Analysis:** Parses text-based PDF, Excel (`.xlsx` / `.xlsm`), CSV/TSV, and JSON inputs in English, Traditional Chinese, and Simplified Chinese, supporting US GAAP, HKFRS, IFRS, and a CAS baseline.
- **Per-Value Provenance & Validation:** Tracks source page or worksheet, raw label and value, mapping method, sign adjustments, and derived-field inputs for every extracted figure, backed by accounting-identity checks.
- **Multi-Company Comparison:** Evaluates 35 registered metrics across fundamentals, valuation, historical performance, and risk using explicit FX records alongside user-supplied market snapshots and price histories.
- **Evidence-Grounded Research Reports:** Runs a deterministic research pipeline with an Evidence Registry (`EV###` records), verified findings (`F###`), structured JSON outputs, and Markdown report templates.
- **Explicit Non-Computed Statuses:** Returns explicit statuses (`skipped`, `incomplete`, `not_comparable`, `invalid_input`) with clear reasons rather than silent defaults or fabricated values.
- **Reproducible Synthetic Examples & Tests:** Includes synthetic datasets and test suites for reproducible local execution without relying on third-party financial data.

---

## 3. Architecture

The repository is structured as four standard Python packages under `skills/<skill>/scripts/`. Inter-Skill reuse is achieved via direct Python imports of public APIs through thin adapters—there is no proprietary Skill-to-Skill invocation protocol, and no Skill duplicates formulas, parsers, or normalization logic from another.

| Layer | Responsibility |
| :--- | :--- |
| **Host LLM / Assistant** | Interprets user requests, selects a Skill or research plan, collects explicit inputs, and explains validated results. |
| **Skill Documentation (`SKILL.md`, `references/`)** | Defines invocation criteria, input/output contracts, conventions, and known limitations for each Skill. |
| **Python Skill Packages** | Performs validation, computation, parsing, normalization, analysis, evidence tracking, and report rendering. |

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

### Dependency Hierarchy

- **Financial Calculator** forms the foundational layer. It relies exclusively on the Python standard library and has no internal Skill dependencies.
- **Financial Statement Analyzer** invokes the Financial Calculator for registered financial ratios via `analysis/calculator_adapter.py`.
- **Stock Comparison** invokes the Financial Statement Analyzer for statement extraction, normalization, validation, ratios, and trends, and the Financial Calculator for registered metrics and risk statistics.
- **Financial Research Assistant** calls the public Python APIs of the Financial Calculator and Stock Comparison, accessing the Financial Statement Analyzer through Stock Comparison's public `FinancialAdapter`.

For detailed execution flows, contracts, and extension points, see [`docs/architecture_overview.md`](docs/architecture_overview.md).

---

## 4. Skills Overview

| Skill | Core Responsibility | CLI Entry Point | Contract |
| :--- | :--- | :--- | :--- |
| **Financial Calculator** | Deterministic, auditable calculations from explicit inputs | `skills/financial-calculator/scripts/calculate.py` | [`SKILL.md`](skills/financial-calculator/SKILL.md) |
| **Financial Statement Analyzer** | Extract, normalize, validate, and analyze financial statements and annual reports | `skills/financial-statement-analyzer/scripts/analyze.py` | [`SKILL.md`](skills/financial-statement-analyzer/SKILL.md) |
| **Stock Comparison** | Compare fundamentals, valuation, historical performance, and risk across two or more companies | `skills/stock-comparison/scripts/compare.py` | [`SKILL.md`](skills/stock-comparison/SKILL.md) |
| **Financial Research Assistant** | Plan and execute research workflows, record evidence, verify findings, and generate reports | `skills/financial-research-assistant/scripts/research.py` | [`SKILL.md`](skills/financial-research-assistant/SKILL.md) |

- **Financial Calculator:** Provides 56 calculations across time value of money, corporate finance, investment valuation, bond valuation, financial ratios, and portfolio & risk. Every call returns a standardized JSON envelope containing `inputs`, `result`, `units`, `formula`, and `assumptions`. Rates default to decimal notation (e.g., 8% as `0.08`) and are converted from percentages only when `rate_unit="percent"` is explicitly specified. See [`conventions.md`](skills/financial-calculator/references/conventions.md) and [`formulas.md`](skills/financial-calculator/references/formulas.md).
- **Financial Statement Analyzer:** Locates primary income statements, balance sheets, and cash flow statements; detects accounting standards from document disclosures; normalizes labels, signs, units, currencies, and periods; validates accounting identities; computes ratios, trends, and deterministic observations; and outputs structured JSON or a 10-section Markdown report. See [`financial_schema.md`](skills/financial-statement-analyzer/references/financial_schema.md) and [`accounting_conventions.md`](skills/financial-statement-analyzer/references/accounting_conventions.md).
- **Stock Comparison:** Operates in `fundamentals`, `historical_performance`, or `auto` mode across two or more companies. Every metric carries an explicit status and reason when uncomputed. Outputs structured JSON and a 12-section Markdown report with explicit currency, period, accounting-basis, and licensing notes. See [`data_schema.md`](skills/stock-comparison/references/data_schema.md) and [`valuation_conventions.md`](skills/stock-comparison/references/valuation_conventions.md).
- **Financial Research Assistant:** Supports five task types (`financial_calculation`, `company_analysis`, `company_comparison`, `historical_performance`, `comprehensive_research`) via five registered capabilities. Validates JSON research plans, executes deterministic steps, logs evidence, verifies findings against recorded evidence, and renders strict JSON or a recommended 15-section Markdown report. See [`task_types.md`](skills/financial-research-assistant/references/task_types.md) and [`orchestration.md`](skills/financial-research-assistant/references/orchestration.md).

---

## 5. Quick Start

### Prerequisites

- **Python 3.10 or newer** *(Note: this release review was verified on Python 3.13.14; Python 3.10–3.12 interpreters were not available in that environment.)*
- **Git**
- **Dependencies (`requirements.txt`):** `pypdf>=5.0` (runtime, for PDF text extraction only) and `pytest>=7.0` (testing).

### Windows (PowerShell)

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

> **Note on Python Imports:** The packages are not installed as a Python distribution. For direct Python usage, add the target `skills/<skill>/scripts/` directory to `sys.path`. `pytest.ini` automatically configures all four `scripts/` directories for the test suite.

Running `examples/demo.py` prints JSON outputs from the Financial Calculator Python API, demonstrating NPV and IRR for `[-100, 60, 60]`, an ambiguous IRR case, WACC, bond pricing, MIRR, and batch ratio calculations.

---

## 6. Usage Examples

> *All bundled example datasets are synthetic and do not represent real companies, market prices, or financial statements.*

### Example 1: Financial Calculator (WACC)

**Inputs:** No files required; explicit numeric parameters are passed directly in the request.

```bash
python skills/financial-calculator/scripts/calculate.py --input '{"calculation": "wacc", "inputs": {"equity_value": 600, "debt_value": 400, "cost_of_equity": 0.12, "cost_of_debt": 0.08, "tax_rate": 0.30}}'
```

- **Verified Output:** Returns a JSON envelope with `ok: true`, `calculation: "wacc"`, `result.wacc: 0.0944`, `result.equity_weight: 0.6`, `result.debt_weight: 0.4`, `result.after_tax_cost_of_debt: 0.056` (floating-point representation `0.055999999999999994`), along with `units`, `formula`, and `assumptions`.
- **Calculation Breakdown:** With 60% equity at 12% and 40% pre-tax debt at 8%, the after-tax cost of debt is `0.08 * (1 - 0.30) = 0.056`, yielding `WACC = 0.6 * 0.12 + 0.4 * 0.056 = 0.0944` (9.44%).

**Python API Equivalent:**

```python
import sys
sys.path.insert(0, "skills/financial-calculator/scripts")
from financial_calculator import Calculator

print(Calculator.value("wacc", {
    "equity_value": 600,
    "debt_value": 400,
    "cost_of_equity": 0.12,
    "cost_of_debt": 0.08,
    "tax_rate": 0.30,
}))
```

### Example 2: Financial Statement Analyzer

**Inputs:** `examples/stock-comparison/aaa_financials.json` — a bundled synthetic normalized financial statement payload for "Alpha Demo Inc." (US GAAP, USD, FY2025 and FY2024).

```bash
python skills/financial-statement-analyzer/scripts/analyze.py --input examples/stock-comparison/aaa_financials.json --ticker AAA --market US --format markdown --output fsa_report.md
```

- **Verified Output:** Exits with code `0` and prints `{"ok": true, "format": "markdown", "output": "fsa_report.md"}`. The generated file follows the 10-section Markdown analysis template. Omitting `--output` prints the Markdown report (or JSON under the default `--format json`) to `stdout`.
- **JSON Inspection:** Under `--format json`, the verified output includes `company.accounting_standard: "US GAAP"`, `company.reporting_currency: "USD"`, periods `FY2025` and `FY2024`, `ratios.FY2025.profitability.gross_margin.value: 0.4` (from synthetic revenue of 1,000 and COGS of 600), and a validation summary of 12 passed, 0 failed, 1 warning, and 0 skipped checks (13 total).

### Example 3: Financial Research Assistant (End-to-End)

**Inputs:** The research plan `examples/financial-research-assistant/comprehensive_research.json` and its referenced synthetic files under `examples/financial-research-assistant/data/` (normalized financial statements, market snapshots, price histories, a benchmark series, and one explicit HKD/USD FX record for two synthetic companies: `AAA` and `0700.HK`).

```bash
python skills/financial-research-assistant/scripts/research.py --config examples/financial-research-assistant/comprehensive_research.json --format markdown --output research_report.md
```

- **Verified Output:** Exits with code `0` and outputs a JSON status line reporting `"status": "completed"`, `"format": "markdown"`, `"output"` set to the resolved file path, and `"missing_inputs": []`. The generated Markdown report contains 15 sections.
- **JSON Inspection:** Running the same plan with `--format json` produces the full structured payload, reporting `completed_modules: ["financial_analysis", "valuation_analysis", "historical_performance", "risk_analysis"]`, 71 evidence records, 39 findings, and `verification.valid: true`. Every quantitative finding links to evidence records with matching values.

Additional bundled plans in `examples/financial-research-assistant/`: `calculation_wacc.json`, `company_analysis.json`, `company_comparison.json`, and `historical_performance.json`.

---

## 7. Data Requirements

This toolkit does not automatically download stock prices, financial reports, benchmarks, or exchange rates, and it does not integrate with external financial APIs. Users must supply their own local data; the Python analysis engine runs entirely offline.

### Supported Input Formats

| Format | Details |
| :--- | :--- |
| **PDF** | Text-based annual reports and 10-K filings (requires `pypdf`). Scanned or image-only PDFs are rejected with `ocr_required` rather than OCR-processed. |
| **Excel** | `.xlsx` and `.xlsm`, parsed via a standard-library OOXML reader (one statement per worksheet). Legacy `.xls` is not supported. |
| **CSV / TSV** | Financial statement tables and market data encoded in UTF-8 or GB18030; comma-, semicolon-, or tab-delimited. |
| **JSON** | Row-based statement tables, pre-normalized financial payloads, market snapshots, price histories, and research plans. |

### Data Requirements by Skill

| Skill | Required | Optional | Not Used / Not Fetched |
| :--- | :--- | :--- | :--- |
| **Financial Calculator** | Explicit calculation inputs supplied by the user or assistant | Rate unit, compounding frequency, model options | Market data, FX rates, financial reports |
| **Financial Statement Analyzer** | One financial statement file per analysis | Company name, ticker, market, currency override, balance basis | Market prices, snapshots, FX conversion |
| **Stock Comparison** | Financial reports (fundamentals & valuation); market snapshots (valuation); price histories (performance & risk) | Benchmarks, `risk_free_rate`, explicit FX records, forward EPS forecast, licensing metadata | Live prices, filings, automatic FX |
| **Financial Research Assistant** | JSON research plan plus local files required by the selected task and modules | Benchmarks, risk-free rate, FX records, licensing metadata, analysis flags, output format | Live prices, filings, forecasts, automatic FX |

> **Scope Notes:** Financial statements are not required for price-only historical performance analysis, and price histories are not required for fundamental analysis alone. Computing the Sharpe ratio requires a user-supplied risk-free rate; beta and correlation require a supplied benchmark price series; cross-currency valuation requires explicit FX records.

### Providing Your Own Data

1. Store local datasets in a dedicated directory such as `data/` at the repository root (`/data/` is git-ignored to prevent accidental commits).
2. Pass file paths explicitly: use `--input` for the Analyzer, `financial_data` and `market_data` in a Stock Comparison config, or `financial_report` / `market_data` in a Financial Research Assistant plan.
3. For Stock Comparison configs, relative paths resolve against the config file's directory. For Financial Research Assistant plans, relative paths resolve against the plan file's directory and must remain within that directory tree.
4. Adhere to the schemas and conventions documented in each Skill's `references/` directory (e.g., `skills/stock-comparison/references/data_schema.md`).

### Data Conventions

- **Currency:** Statement figures remain in their reporting currency with no automatic conversion. Cross-currency comparisons require an explicit `comparison_currency` and user-supplied FX records specifying source, target, rate, date, and source note. Conflicting currency overrides are rejected.
- **Reporting Periods:** Periods are canonicalized latest-first regardless of source column order. Year-over-year comparisons require matching period types and consecutive fiscal years. Stock Comparison aligns companies by period ID; mismatched periods are marked `not_comparable`. Flow-based valuation multiples are annual-period only (no TTM construction or interim annualization).
- **Financial Units:** Reporting units (thousands, millions, etc.) are detected from statement headers and scaled consistently. Per-share values are not scaled. The CAS adapter does not auto-scale ten-thousand ("wan") units.
- **Accounting Standards:** US GAAP, HKFRS, IFRS, and a CAS baseline are detected from document disclosures rather than ticker or exchange. Standards are not converted across frameworks; differing standards and accounting bases are explicitly flagged.
- **Historical Prices:** Close prices are used by default (price returns, excluding dividends); adjusted close is opt-in via `use_adjusted_close`. Missing prices are omitted without forward-filling. Duplicate conflicting dates, non-positive prices, and invalid dates mark the series `invalid_input`. Differing US and Hong Kong trading calendars are reconciled via common-date intersection. Returns are computed in local trading currency without removing FX effects.
- **Missing Data:** Missing or unavailable inputs yield explicit `skipped`, `incomplete`, `not_comparable`, or `invalid_input` statuses with reasons. Values are never fabricated or silently defaulted.

---

## 8. Technical Design

### Core Engineering Principles

- **Modular Skills:** Each Skill is self-contained under `skills/<skill>/` with a `SKILL.md` contract, `references/` documentation, a CLI entry point, and an importable Python package.
- **Reusable Public Python APIs:** Downstream Skills call upstream public classes and functions through thin adapters rather than duplicating business logic.
- **Deterministic Execution:** Identical inputs and options always produce identical outputs—free from randomness, network calls, or hidden model behavior.
- **Structured JSON Interfaces:** Outputs are strictly JSON-compatible. The Financial Calculator uses a standard result envelope (`calculation`, `inputs`, `result`, `units`, `formula`, `assumptions`), while other Skills return versioned result objects carrying `schema_version`.
- **Strict Input Validation:** Types, numeric ranges, units, currencies, periods, and file paths are validated upfront, returning typed structured errors and documented CLI exit codes.
- **Provenance & Evidence Tracking:** Extracted statement values retain source page/sheet, raw label/value, mapping method, and sign handling; the Financial Research Assistant binds findings directly to `EV###` evidence records.
- **Offline-First Runtime:** Zero network access, market-data APIs, web scraping, or LLM calls inside the Python packages.

### Financial Research Assistant Pipeline

The assistant executes a deterministic, evidence-driven pipeline:

```text
Research Plan
  -> Planner        Validate JSON safety, task type, fields, paths, and inputs; compile execution steps
  -> Executor       Invoke registered capabilities via adapters; record evidence and findings
  -> Validator      Verify result schema, evidence IDs, finding references, and value consistency
  -> Report Builder Render structured JSON or a verified Markdown report
```

#### Evidence Registry & Verification

The **Evidence Registry** is populated during execution and audited prior to report rendering:

- **`EV###` Evidence Records:** Capture company, metric, value, unit, currency, period, status, reason, formula, method, calculator, inputs, assumptions, limitations, and source provenance.
- **`F###` Findings:** Reference existing evidence records. Structured value references must match recorded evidence values, and comparative findings must cover every compared company for the given metric.
- **Status & Hypothesis Discipline:** Incomplete, skipped, or not-comparable evidence produces only limited findings. Hypotheses must be explicitly tagged `type=hypothesis` and `status=hypothesis`.
- **Verification Gate:** `verify_result()` rejects `NaN`/`Infinity`, broken references, and coverage violations. Both JSON and Markdown report builders raise `ReportVerificationError` upon verification failure.

#### Plan Security & CLI Exit Codes

Unknown fields, unsupported task or analysis types, non-finite numbers, callables, modules, expressions, and shell commands are strictly rejected. Local paths must use supported file extensions and resolve within `base_dir` (the plan file's directory for CLI runs).

`research.py` CLI exit codes:
- `0` — `completed`
- `1` — `failed` or invalid configuration
- `2` — `needs_input`
- `3` — `partial`

---

## 9. Testing and Validation

Run the test suite with `pytest`:

```bash
python -m pytest
```

**Latest Verified Run** *(2026-12-20 · Python 3.13.14 · pytest 9.2.0)*:

| Collected | Passed | Failed | Skipped |
| :---: | :---: | :---: | :---: |
| 766 | 711 | 0 | 55 |

> *Test counts evolve alongside the codebase; run `python -m pytest` for current results. The 55 skipped tests are optional local real-report integration tests that remain skipped unless third-party fixtures are provided locally.*

### Test Suite Layout

| Location | Scope |
| :--- | :--- |
| `tests/test_*.py` | Financial Calculator unit, reference-value, solver, CLI, and Skill-structure tests |
| `tests/fsa/` | Financial Statement Analyzer parser, normalization, validation, analysis, and CLI tests (synthetic data) |
| `tests/sc/` | Stock Comparison loaders, normalization, fundamentals, valuation, performance, risk, reporting, CLI, and audit-regression tests (synthetic data) |
| `tests/fra/` | Financial Research Assistant task types, validation, evidence, reporting, offline execution, and release-remediation tests (synthetic data) |
| `tests/integration/` | Optional local tests against four real annual reports (skipped by default) |

The suite validates textbook and independent reference values, boundary conditions (zero rates, singular covariance matrices, zero-variance portfolios, multiple IRR roots), invalid inputs, numerical cross-checks (e.g., NPV at IRR equals zero; bond price at YTM equals market price), accounting identities, status and provenance contracts, JSON safety, CLI contracts, and Skill structure documentation.

The public test suite uses synthetic data exclusively. The optional local integration suite (`tests/integration/`) can validate against locally supplied copies of four real annual reports (Guardant Health, Tempus AI, Tencent Holdings, and Xiaomi Corporation) and local golden files using SHA-256 checksums and an explicit `--run-real-reports` flag. Because those reports and golden files are not distributed with this repository, they were not executed during this review.

---

## 10. Known Limitations

### Financial Calculator
- No market-data access, currency conversion, inflation modeling, or tax modeling beyond the WACC tax shield. Missing inputs raise errors rather than producing estimates.
- Bond models are option-free, single-currency, and fixed-coupon. They do not support credit spreads, embedded options, ex-dividend periods, settlement lag, business-day adjustments, 30E/360, or ISDA Actual/Actual conventions.
- Exact IRR root isolation for non-conventional cash flows is limited to 400 periods (conventional cash flows have no degree limit). Near-multiple roots are flagged `ill_conditioned`; `mirr` is recommended as the stable alternative.
- DCF and DDM use annual cash flows with optional `mid_year_convention`; quarterly and monthly DCF models are not provided.
- `cost_of_equity` supports CAPM, dividend growth, and bond yield plus risk premium only; multi-factor models are not included.

### Financial Statement Analyzer
- Parses primary financial statements only; footnotes are not used to adjust reported values. Does not produce FX conversions, inflation adjustments, industry benchmarks, or composite health scores.
- Scanned or image-only PDFs require external OCR prior to analysis; legacy `.xls` files must be converted to `.xlsx` or CSV.
- Average-balance ratios (ROA, ROE, DuPont, turnover) are skipped when the prior comparable balance is unavailable; ending balances require `--balance-basis ending`.
- `quick_ratio` is skipped when inventory is unavailable; `cash_conversion` requires positive net income; lease liabilities are excluded from `total_debt`; a partially derived `total_debt` is marked incomplete.
- CAS support is a documented baseline for common line items rather than exhaustive coverage of all CAS presentation variants; ten-thousand ("wan") units are not auto-scaled.
- Observations are deterministic signals derived from reported figures—not predictions, fraud allegations, or insolvency conclusions.

### Stock Comparison
- Strictly offline: snapshots, price histories, benchmarks, forecasts, and FX rates are user-supplied and are not reconciled against live market data or filings.
- Fundamental comparisons require aligned period IDs. Mismatched periods, differing accounting bases or standards, and missing FX records yield `not_comparable` or `incomplete` rows; no accounting-standard conversion is performed.
- No diluted EPS, share-class aggregation, lease-liability adjustments, or non-controlling-interest adjustments. Enterprise value is marked incomplete when debt or cash is missing or partially derived; partial-debt leverage metrics are marked incomplete with a provisional value only.
- Valuation combines snapshot prices and share counts with reporting-period statement figures; differing observation dates are flagged. Flow-based multiples are annual-period only (no TTM construction or interim annualization).
- Historical returns use local trading currencies and close prices by default (adjusted close is opt-in). Cross-currency returns are not translated, and correlation/beta use local-currency simple returns on common trading dates.

### Financial Research Assistant
- Offline orchestration only; inherits all assumptions and limitations of the underlying Skills.
- Single-company analysis is restricted to financial statement categories. Valuation and historical performance require two or more companies because Stock Comparison requires at least two.
- Each `financial_calculation` plan executes one registered Financial Calculator calculation.
- Findings are deterministic, evidence-backed statements and factual relative observations—not forecasts, ratings, or investment advice. Hypotheses must be explicitly labeled.
- Markdown verification validates structured evidence, references, values, coverage, and statuses; it does not audit unrestricted natural language generated by an external assistant.

---

## 11. Project Structure

```text
.
├── README.md
├── LICENSE                              # MIT License for original project code
├── DATA_LICENSE.md                      # Third-party data and output boundaries
├── CONTRIBUTING.md
├── PUBLICATION_MANIFEST.md              # Release inclusion/exclusion notes
├── requirements.txt                     # pypdf (runtime) and pytest (test)
├── pytest.ini                           # Test paths and Skill pythonpath entries
├── docs/
│   └── architecture_overview.md         # Skill dependencies, flows, and extension points
├── skills/
│   ├── financial-calculator/
│   │   ├── SKILL.md
│   │   ├── references/                  # Conventions, formulas, ratio definitions
│   │   └── scripts/
│   │       ├── calculate.py             # JSON-in / JSON-out CLI
│   │       └── financial_calculator/
│   ├── financial-statement-analyzer/
│   │   ├── SKILL.md
│   │   ├── agents/ui_metadata.yaml
│   │   ├── assets/report_template.md
│   │   ├── references/                  # Schema, accounting, mappings, methods, output
│   │   └── scripts/
│   │       ├── analyze.py               # CLI: JSON or Markdown output
│   │       └── financial_statement_analyzer/
│   ├── stock-comparison/
│   │   ├── SKILL.md
│   │   ├── agents/ui_metadata.yaml
│   │   ├── assets/comparison_report_template.md
│   │   ├── references/                  # Data schema, valuation, methods, data usage
│   │   └── scripts/
│   │       ├── compare.py               # CLI: JSON or Markdown report
│   │       └── stock_comparison/
│   └── financial-research-assistant/
│       ├── SKILL.md
│       ├── agents/ui_metadata.yaml
│       ├── assets/research_report_template.md
│       ├── references/                  # Task types, schema, orchestration, evidence, reporting
│       └── scripts/
│           ├── research.py              # CLI: JSON or Markdown research result
│           └── financial_research_assistant/
├── tests/
│   ├── test_*.py                        # Financial Calculator tests
│   ├── fsa/                             # Financial Statement Analyzer synthetic tests
│   ├── sc/                              # Stock Comparison synthetic tests
│   ├── fra/                             # Financial Research Assistant synthetic tests
│   ├── integration/                     # Optional local real-report tests (skipped by default)
│   ├── fixtures/                        # Local real PDFs (git-ignored; README tracked)
│   └── golden/                          # Local real-company golden files (git-ignored)
└── examples/
    ├── demo.py                          # Python API demo
    ├── natural_language_requests.md     # Request -> calculation mapping
    ├── stock-comparison/                # Synthetic company datasets and comparison config
    └── financial-research-assistant/    # Synthetic datasets and five research plans
```

---

## 12. Development Background

The repository was developed across four implementation phases:

1. **Financial Calculator:** Core deterministic calculation engine, registry, and CLI, later expanded with MIRR, date-based bond models, and explicit mid-year convention support.
2. **Financial Statement Analyzer:** Multi-format parsing (PDF/Excel/CSV/JSON), normalization, accounting-standard adapters, validation, and financial analysis.
3. **Stock Comparison:** Offline multi-company fundamental, valuation, historical performance, and risk comparison reusing Skills 1 and 2.
4. **Financial Research Assistant:** Workflow planning, execution, evidence tracking, verification, and report generation over the three Skill APIs.

A subsequent financial-correctness audit hardened Stock Comparison's valuation period rules, incomplete-debt handling, currency caveats, and provenance tracking. The repository currently contains all four implemented Skills, with public examples and tests relying exclusively on synthetic data.

---

## 13. Contributing

Contributions are welcome. Please review [`CONTRIBUTING.md`](CONTRIBUTING.md) for development setup, coding and documentation conventions, financial correctness requirements, and guidelines for adding new calculations or data sources.

**Submission Restrictions:** Do not submit API credentials, private data, unlicensed market datasets, copyrighted financial reports without permission, or real-company golden datasets. Regression tests are expected for any changes to calculations, parsers, normalization rules, or validation behavior.

---

## 14. License

Original project code, documentation, tests, and synthetic examples are licensed under the [MIT License](LICENSE) (Copyright © 2026 Xiangtong Yuan).

The MIT License does not cover third-party annual reports, filings, market datasets, exchange rates, benchmarks, images, or other third-party content. See [`DATA_LICENSE.md`](DATA_LICENSE.md) for software scope, third-party data boundaries, user responsibilities, and research output considerations. `pypdf` is installed separately under its own license.

---

## 15. Disclaimer

This project is intended solely for educational and research purposes. It does not provide personalized investment, financial, legal, or tax advice, nor does it generate buy, sell, or hold recommendations.

Financial calculations may contain errors, input data may be incomplete or inaccurate, and historical performance does not guarantee or predict future results. Users should independently verify critical results and review the data conventions and limitations documented for each Skill. The software is provided "as is" without warranties of any kind, as stated in the MIT License. This disclaimer does not substitute for accurate calculations, proper validation, or compliance with any licenses required for the data you use.