# Architecture Overview

This document explains how the four Skills in FinTech Research Skills are
structured, how they depend on each other, and how data moves through them.
For the full input/output contract of a Skill, see its `SKILL.md` and
`references/` directory.

## 1. Design principles

- **Deterministic Python core.** Every calculation, parser step, validation
  rule and report renderer is implemented in Python. No runtime package calls
  an LLM, a network service or a market-data API.
- **LLM as host, not dependency.** The host assistant interprets a natural
  language request, selects a Skill or builds a research plan, and explains
  validated results. The Python packages themselves contain no model code.
- **Reuse through public Python APIs.** Downstream Skills call the public
  classes and functions of upstream Skills through small adapters. Formulas,
  parsers and normalization rules are not duplicated.
- **Structured results.** Every Skill returns JSON-compatible dictionaries with
  an explicit status, provenance, assumptions, warnings and limitations.
- **Offline and user-supplied data.** Financial statements, market snapshots,
  price histories, benchmarks, FX rates and risk-free rates are provided
  locally by the user.

## 2. Component map

| Skill | Python package | Public API (selection) | CLI | Depends on |
|---|---|---|---|---|
| Financial Calculator | `financial_calculator` | `Calculator`, `calculate`, `list_calculations`, `describe_calculation`, `list_specs`, module functions such as `npv`, `irr`, `wacc`, `dcf`, `bond_price_on_date` | `skills/financial-calculator/scripts/calculate.py` | Python standard library |
| Financial Statement Analyzer | `financial_statement_analyzer` | `FinancialStatementAnalyzer`, `analyze`, `analyze_to_markdown`, `get_capabilities`, `list_ratios`, `describe_fields` | `skills/financial-statement-analyzer/scripts/analyze.py` | `financial_calculator`; `pypdf` for PDF input only |
| Stock Comparison | `stock_comparison` | `StockComparator`, `compare`, `build_json`, `build_markdown`, `get_capabilities`, `list_metrics` | `skills/stock-comparison/scripts/compare.py` | `financial_statement_analyzer`, `financial_calculator` |
| Financial Research Assistant | `financial_research_assistant` | `FinancialResearchAssistant`, `validate_plan`, `execute`, `generate_report`, `verify_result` | `skills/financial-research-assistant/scripts/research.py` | `financial_calculator`, `stock_comparison`; reaches the Analyzer through Stock Comparison's public `FinancialAdapter` |

The packages are ordinary importable Python packages under
`skills/<skill>/scripts/`. They are not installed as a Python distribution;
add the relevant `scripts/` directory to `sys.path`, or rely on the
`pythonpath` entries in `pytest.ini`. When a sibling package is not already
importable, the adapters locate the sibling `scripts/` folder inside this
repository.

## 3. Dependency graph

```mermaid
flowchart TD
    FRA["Financial Research Assistant<br/>financial_research_assistant"]
    SC["Stock Comparison<br/>stock_comparison"]
    FSA["Financial Statement Analyzer<br/>financial_statement_analyzer"]
    CALC["Financial Calculator<br/>financial_calculator"]
    PYPDF["pypdf<br/>PDF text extraction"]
    STDLIB["Python standard library"]

    FRA -->|"CalculatorAdapter"| CALC
    FRA -->|"ComparisonAdapter"| SC
    FRA -->|"StatementAdapter -> FinancialAdapter"| SC
    SC -->|"FinancialAdapter"| FSA
    SC -->|"CalculatorAdapter"| CALC
    FSA -->|"analysis/calculator_adapter.py"| CALC
    FSA -.->|"PDF input only"| PYPDF
    CALC --> STDLIB
    FSA --> STDLIB
    SC --> STDLIB
    FRA --> STDLIB
```

There is no native Skill-to-Skill invocation protocol in this repository.
All reuse is direct Python reuse of public APIs through thin adapters:

- `stock_comparison.adapters.FinancialAdapter` calls the Financial Statement
  Analyzer for financial statement inputs.
- `stock_comparison.adapters.CalculatorAdapter` and
  `financial_statement_analyzer.analysis.calculator_adapter` call
  `financial_calculator.Calculator`.
- The Financial Research Assistant calls `financial_calculator.Calculator`,
  `stock_comparison.StockComparator`, and (through Stock Comparison's
  `FinancialAdapter`) the Financial Statement Analyzer.
- No adapter copies a formula, parser or normalization rule from the Skill it
  calls.

## 4. Execution flows

### 4.1 Financial Calculator

1. Receive a calculation name and an `inputs` object.
2. Look up metadata in the registry (`registry.py`): parameters, types, units,
   rate flags, outputs, formula and assumptions.
3. Validate inputs and convert rate parameters only when the caller requests
   `rate_unit="percent"`.
4. Run the calculation function in `tvm.py`, `corporate.py`, `valuation.py`,
   `bond.py`, `bond_dated.py`, `ratios.py` or `portfolio.py`.
5. Return the standard envelope: `calculation`, `inputs`, `result`, `units`,
   `formula`, `assumptions`.

The CLI adds `ok: true` and prints JSON. Errors become typed exceptions or a
structured `{"ok": false, "error": ...}` payload with exit code `1`, while
malformed requests exit with code `2`.

### 4.2 Financial Statement Analyzer

1. **Read** the input file: text-based PDF (`pypdf`), `.xlsx`/`.xlsm`, `.csv`/
   `.tsv`, or `.json` (row-based tables or a pre-normalized payload).
2. **Extract** the income statement, balance sheet and cash flow statement
   using statement titles, numeric density and section context. Scanned or
   image-only PDFs are rejected with an `ocr_required` status.
3. **Detect the accounting standard** (US GAAP, HKFRS, IFRS or the CAS
   baseline) from document disclosures and select the matching adapter.
4. **Normalize** labels, signs, reporting units, currencies and periods, and
   keep per-value provenance (page/sheet, raw label and value, mapping method,
   sign adjustment, derived-field inputs).
5. **Validate** accounting identities and consistency rules.
6. **Analyze**: ratios (registered calculator metrics plus analyzer-specific
   ratios), cash flow metrics, efficiency turnover, trends and deterministic
   observations.
7. **Render** a structured JSON result or the 10-section Markdown report.

### 4.3 Stock Comparison

1. **Load** financial data (statement files, normalized payloads or completed
   analyzer results) and local market data (snapshots, price series,
   benchmarks, FX records) from CSV, XLSX or JSON.
2. **Normalize** tickers (US symbols and Hong Kong `.HK` codes), currencies
   and FX records, and reporting periods.
3. **Reuse upstream Skills** through `FinancialAdapter` (Financial Statement
   Analyzer) and `CalculatorAdapter` (Financial Calculator).
4. **Analyze** the requested modules: fundamentals, valuation, historical
   performance and risk. Every metric is marked `computed`, `skipped`,
   `incomplete`, `not_comparable` or `invalid_input`, with a reason when it is
   not computed.
5. **Compare** rows across companies, render deterministic key differences
   and data-quality notes, and attach warnings, limitations and licensing
   metadata.
6. **Render** the JSON result or the 12-section Markdown comparison report.

### 4.4 Financial Research Assistant

The assistant converts a JSON research plan into deterministic execution over
the other three Skills:

```mermaid
flowchart LR
    PLAN["Research plan JSON"] --> PL["Planner<br/>validate, resolve paths, compile steps"]
    PL --> EX["Executor<br/>run registered capabilities"]
    EX -->|"calculate_financial_metric"| C1["Financial Calculator API"]
    EX -->|"analyze_financial_statements"| C2["Stock Comparison FinancialAdapter<br/>-> Financial Statement Analyzer"]
    EX -->|"compare_companies"| C3["StockComparator"]
    EX -->|"analyze_historical_performance"| C3
    C1 --> EV["Evidence Registry<br/>EV### evidence, F### findings"]
    C2 --> EV
    C3 --> EV
    EV --> VAL["Validator<br/>verify_result"]
    VAL -->|"valid"| RB["Report Builder<br/>JSON or Markdown"]
    VAL -->|"invalid"| ERR["ReportVerificationError"]
```

- **Planner** checks JSON safety, task type, allowed fields, ticker validity,
  registered calculation parameters, path confinement to `base_dir`, file
  extensions and missing inputs, then compiles steps. A plan cannot name
  callables, modules, dynamic expressions or shell commands.
- **Executor** runs the compiled steps through a fixed capability registry
  (`calculate_financial_metric`, `analyze_financial_statements`,
  `compare_companies`, `analyze_historical_performance`; report generation is
  exposed through `generate_report`). A module with missing inputs is skipped
  with a reason; upstream warnings, limitations, validation summaries,
  missing data and licensing records are preserved.
- **Evidence Registry** stores one deduplicated `EV###` record per
  quantitative result (company, metric, value, unit, currency, period,
  status, reason, formula, method, calculator, inputs, assumptions,
  limitations, source provenance). Deterministic `F###` findings reference
  evidence IDs, and structured value references must match recorded evidence
  values.
- **Validator** checks JSON safety (no NaN or Infinity), evidence and finding
  IDs, statuses, value matching, comparative coverage and missing-data
  disclosure. The JSON and Markdown builders reject results that fail
  verification.
- **Report Builder** renders deterministic JSON or the recommended 15-section
  Markdown research report. Facts, calculations, factual relative
  observations and explicitly labelled hypotheses stay separated.

Top-level statuses are `completed`, `partial`, `failed` and `needs_input`
(with dotted `missing_inputs` paths). CLI exit codes are `0` completed, `3`
partial, `2` needs_input, and `1` failed or invalid configuration.

## 5. Offline and security boundaries

- No Skill runtime module imports network, scraping, market-data or LLM
  client libraries. The only third-party runtime import is `pypdf`, used for
  PDF text extraction.
- No market data, exchange rates, forecasts or financial reports are
  downloaded or bundled. The public examples and public tests use synthetic
  data only.
- Research plan paths are validated and must remain inside the plan's base
  directory; symlink escapes, URLs and unsupported extensions are rejected.
  Plan input paths resolve against the CLI config file's directory; `--output`
  resolves against the current working directory.
- All CLI errors are structured JSON. See each Skill's `SKILL.md` for its
  exact exit-code contract.

## 6. Extension points

- **Financial Calculator**: register metadata and parameters in `registry.py`
  and implement the calculation in the matching module. The registry drives
  discovery, validation, percentage conversion and documentation metadata.
- **Financial Statement Analyzer**: extend field aliases in
  `normalization/field_mapping.py`, parsers in `parsers/`, accounting
  adapters in `adapters/`, and analysis modules in `analysis/`.
- **Stock Comparison**: extend data loading in `data_loader.py` and analysis
  modules under `analysis/`; metrics are catalogued in `registry.py`.
- **Financial Research Assistant**: register new capabilities and explicit
  handlers in `registry.py`; keep plan validation rules closed and
  deterministic.

See `CONTRIBUTING.md` for testing, documentation and data-licensing rules that
apply to any change.

## 7. Related documentation

- `README.md` - project overview, quick start, data requirements, limitations
- `skills/financial-calculator/SKILL.md` and `references/`
- `skills/financial-statement-analyzer/SKILL.md` and `references/`
- `skills/stock-comparison/SKILL.md` and `references/`
- `skills/financial-research-assistant/SKILL.md` and `references/`
- `DATA_LICENSE.md` - software license scope and third-party data boundaries
- `CONTRIBUTING.md` - development workflow and contribution rules
