---
name: financial-research-assistant
description: Offline, evidence-grounded financial research assistant that turns structured research plans into deterministic execution workflows over the Financial Calculator, Financial Statement Analyzer and Stock Comparison Skills. Supports single financial calculations (WACC, CAPM, NPV, IRR, ratios), single-company financial statement analysis, multi-company fundamental and valuation comparison, historical market performance and risk analysis, and comprehensive research reports for US-listed and Hong Kong-listed companies. Produces strict JSON and verified Markdown reports with an evidence registry linking every quantitative finding to its source, calculation method, assumptions and limitations. Use when the user asks to calculate a financial metric, analyze a company's financial statements, compare two or more companies, compare historical stock performance, or generate a comprehensive evidence-backed investment research report from local CSV, Excel, JSON or PDF data. Never retrieves market data, never calls an LLM from Python, never fabricates financial values, and never produces buy/sell/hold recommendations.
---

# Financial Research Assistant

## What this skill does

The Financial Research Assistant is the orchestration layer over the three
implemented Skills. It converts a validated research plan into executable
capability steps, coordinates the existing Skills, validates results, records
evidence, and generates deterministic JSON and Markdown research reports.

It does not reimplement any financial calculation, parser, normalization rule
or comparison convention. Every number is produced by:

- **Financial Calculator** (`financial_calculator.Calculator`) for registered
  calculations such as WACC, CAPM, NPV, IRR, DCF and financial ratios.
- **Financial Statement Analyzer** for parsing, normalizing, validating and
  computing ratios and trends from financial statements.
- **Stock Comparison** (`stock_comparison.StockComparator`) for multi-company
  fundamentals, valuation, historical performance, risk and currency handling
  (Stock Comparison itself reuses the Analyzer and Calculator).

The Skill lives under `skills/financial-research-assistant/`:

- `scripts/financial_research_assistant/` - independently importable Python package
- `scripts/research.py` - command-line entry point (JSON or Markdown output)
- `references/` - task types, schemas, orchestration, evidence rules, reporting guidelines
- `assets/research_report_template.md` - recommended Markdown report skeleton
- `agents/ui_metadata.yaml` - display metadata

It operates entirely offline. The Python package makes no network requests,
calls no LLM API, executes only registered capabilities, and never evaluates
user-supplied expressions, modules, shell commands or arbitrary callables.

## When to use this skill

Use this skill when the user asks for one of the five supported research tasks
using data they supply locally:

1. **Financial calculation** - "Calculate the WACC of this company" or any
   registered Financial Calculator calculation.
2. **Single-company financial analysis** - "Analyze Tencent's profitability
   and leverage" from a local financial report.
3. **Company comparison** - "Compare Guardant Health and Tempus AI" or
   "Compare Apple and Tencent" fundamentals, valuation and/or market data.
4. **Historical market performance** - "Compare the historical performance of
   AAPL and MSFT" using local price series only (no financial statements required).
5. **Comprehensive financial research** - a combined report using whichever
   Skills are supported by the supplied data.

Do not use this skill for real-time quotes, scraping, automatic market data
retrieval, price forecasting, portfolio execution, buy/sell/hold advice, or
tasks that require data the user has not supplied.

## Workflow

1. Interpret the user's natural language request and identify the task type,
   companies and available local files. Ask for missing required files or
   parameters; never invent them.
2. Build a JSON-compatible research plan using the schema in
   `references/research_schema.md`. Company identifiers must be valid US
   symbols or unambiguous Hong Kong codes.
3. Call the Python API `FinancialResearchAssistant.execute(plan, base_dir=...)`
   or run `scripts/research.py --config plan.json`. The planner validates and
   compiles the plan, the executor runs registered capabilities, the validator
   verifies evidence and findings, and the report builder renders output.
4. Read the structured result and/or generated Markdown report. If status is
   `needs_input`, ask the user for the listed missing inputs. If `partial` or
   `failed`, report the completed modules and the structured errors/limitations.
5. When explaining results in natural language, follow the rules in
   `references/reporting_guidelines.md`: use only validated results, keep
   numbers exactly as calculated, disclose missing data and limitations, and
   never produce investment recommendations.

## Task types and required inputs

| Task type | Required inputs | Existing Skills used | Result modules |
| --- | --- | --- | --- |
| `financial_calculation` | `calculation`, `inputs` (registered calculator parameters) | Financial Calculator | `financial_calculation` |
| `company_analysis` | one company with `financial_report` (PDF/XLSX/CSV/JSON, normalized payload or completed analyzer result) | Financial Statement Analyzer (through its public adapter) | `financial_analysis` |
| `company_comparison` | two or more companies; financial reports for fundamental/valuation modules; `market_data.snapshots` for valuation; `market_data.prices` for historical/risk | Stock Comparison (which reuses the Analyzer and Calculator) | `financial_analysis`, `valuation_analysis`, `historical_performance`, `risk_analysis` |
| `historical_performance` | two or more companies with `market_data.prices`; optional `benchmarks` and `risk_free_rate` | Stock Comparison | `historical_performance`, `risk_analysis` |
| `comprehensive_research` | two or more companies; any combination of financial reports, snapshots, prices, benchmarks and FX rates | Stock Comparison (fundamentals/valuation and historical/risk steps) | whichever modules have data |

Optional inputs: `analysis` flags, `period`, `comparison_currency`, `risk_free_rate`,
`options` (`use_adjusted_close`, `annualization_periods`), `output`
(`format`: `json|markdown`, `language`: `en`), and `licensing` metadata.
See `references/task_types.md` and `references/research_schema.md`.

## Running the assistant

### Command line

```bash
# Run any example plan (all example data is synthetic)
python skills/financial-research-assistant/scripts/research.py \
  --config examples/financial-research-assistant/calculation_wacc.json

python skills/financial-research-assistant/scripts/research.py \
  --config examples/financial-research-assistant/comprehensive_research.json \
  --format markdown --output report.md
```

- Relative file paths inside the plan are resolved against the plan file's
  directory. Paths must remain inside that directory tree, have supported
  extensions (`.pdf`, `.xlsx`, `.csv`, `.json` for financial reports;
  `.csv`, `.xlsx`, `.json` for market data) and point to existing regular files.
- `--output` relative paths are resolved against the current working directory;
  plan input paths always resolve against the plan file's directory.
- Exit codes: `0` completed, `3` partial, `2` needs_input, `1` failed or
  malformed configuration. Errors are structured JSON on stdout.

### Python API

```python
import sys
sys.path.insert(0, "skills/financial-research-assistant/scripts")

from financial_research_assistant import FinancialResearchAssistant

assistant = FinancialResearchAssistant()

plan = {
    "request_id": "research-001",
    "task_type": "comprehensive_research",
    "companies": [
        {"ticker": "AAA", "financial_report": "data/aaa_financials.json"},
        {"ticker": "0700.HK", "financial_report": "data/hk0700_financials.json"},
    ],
    "market_data": {
        "snapshots": "data/snapshots.csv",
        "prices": {"AAA": "data/aaa_prices.csv", "0700.HK": "data/hk0700_prices.csv"},
        "benchmarks": {"AAA": "data/aaa_benchmark_prices.csv"},
        "risk_free_rate": 0.04,
        "fx_rates": [{
            "source_currency": "HKD", "target_currency": "USD", "rate": 0.128,
            "rate_date": "2025-12-31", "source": "user-supplied rate",
        }],
    },
    "comparison_currency": "USD",
    "output": {"format": "markdown", "language": "en"},
}

validation = assistant.validate_plan(plan, base_dir="examples/financial-research-assistant")
result = assistant.execute(plan, base_dir="examples/financial-research-assistant")
markdown = assistant.generate_report(result, format="markdown")
```

Public API: `execute()`, `validate_plan()`, `get_capabilities()`,
`generate_report()`. The package is importable and usable without an LLM.

## Research plan and result contract

- A plan is a JSON object with `task_type`, task-specific fields, companies,
  optional market data / analysis flags / output settings. Unknown top-level
  fields, unsupported task types, unsupported analysis modules, arbitrary
  callables, non-finite numbers and non-JSON values are rejected.
- Every computed metric carries status `computed`; other statuses are
  `skipped`, `incomplete`, `not_comparable` and `invalid_input`, each with a
  reason. Non-computed metrics have no numeric `value`.
- Top-level result statuses: `completed` (all requested modules completed),
  `partial` (some completed, some skipped/failed), `failed` (no usable result)
  and `needs_input` (required inputs missing).
- The result includes `companies`, `execution`, `completed_modules`,
  `skipped_modules`, `failed_modules`, `missing_inputs`, `results`, `evidence`,
  `findings`, `warnings`, `errors`, `limitations`, `missing_data`,
  `data_sources`, `sources`, `calculation_assumptions`, `licensing`,
  `validation` and `verification`.
- See `references/research_schema.md` for the complete field contract.

## Evidence, validation and provenance

- Evidence records receive deterministic IDs (`EV001`, ...), are deduplicated,
  and record company, metric, value, unit, currency, period, status, reason,
  formula, method, calculator, inputs, assumptions, limitations and source
  provenance (document, pages/sheets, raw labels/values, mapping method,
  snapshot source and observation date).
- Findings receive deterministic IDs (`F001`, ...). Supported quantitative
  findings reference existing evidence IDs and structured value references
  that must exactly match evidence values; comparative findings must cover
  every compared company with the same metric. Incomplete, skipped or
  not-comparable evidence cannot support definitive conclusions; data gaps are
  reported as limited findings and in Data Quality and Limitations.
- Hypotheses must be explicitly labelled with type `hypothesis` and status
  `hypothesis`. The deterministic package does not generate hypotheses;
  external commentary must mark unsupported interpretations as hypotheses.
- Deterministic report verification runs before JSON/Markdown output and
  raises a structured error if references, values, statuses or labels fail.
- See `references/evidence_rules.md`.

## Reporting guidelines for the host LLM

When the host assistant explains or reformats results:

1. Use only validated research results from this Skill. Never invent financial
   values, source references, company descriptions or citations.
2. Do not change calculated numbers, units, currency labels or reporting periods.
3. Do not conceal missing data, skipped/incomplete metrics, accounting standard
   differences or other limitations.
4. Keep reported facts, deterministic calculations, factual relative
   observations and analytical interpretations clearly separated. Present
   hypotheses explicitly as unverified interpretations.
5. Keep conclusions proportional to evidence. Explain trade-offs rather than
   asserting that one ratio makes a company a better investment.
6. Do not claim real-time market knowledge. All data is user-supplied and the
   package is offline.
7. Never produce buy, sell or hold recommendations or price targets.
8. The Python package never calls an LLM; natural language interpretation is
   the host assistant's responsibility using these instructions.

Full rules are in `references/reporting_guidelines.md`.

## Output contract

- **JSON**: strict JSON (no NaN/Infinity), full structured result including
  evidence, findings, provenance, warnings, limitations and verification.
- **Markdown**: deterministic report following
  `assets/research_report_template.md` with up to 15 sections; sections with no
  supporting data are omitted. Facts, calculations and relative observations
  are labelled separately and the report is not investment advice.
- **Calculation tasks** include a `Calculation Results` section showing the
  calculator outputs, units and formulas.

## References

- `references/task_types.md` - five task types, required/optional inputs and examples.
- `references/research_schema.md` - plan, result, evidence and finding schemas.
- `references/orchestration.md` - planner, capability registry, executor, validator, adapters.
- `references/evidence_rules.md` - evidence registry, provenance and verification rules.
- `references/reporting_guidelines.md` - rules for the host LLM and report generation.
- `assets/research_report_template.md` - recommended 15-section report template.

## Limitations

- Offline only: all financial reports, market snapshots, price histories,
  benchmarks, FX rates and forecasts must be supplied by the user. Nothing is
  fetched, reconciled or verified against live data or filings APIs.
- Financial Statement Analyzer and Stock Comparison limitations remain in full
  force: no accounting standard conversion, no TTM construction, annual-period
  valuation flow multiples only, no diluted EPS or share-class adjustments,
  no lease/investment/NCI adjustments, local-currency historical returns,
  explicit FX conversion only, and incomplete debt propagation.
- Single-company analysis supports financial statement analysis only
  (profitability, liquidity, leverage, cash flow, efficiency). Valuation and
  historical performance require two or more companies because Stock
  Comparison requires at least two companies. Use `company_comparison` or
  `comprehensive_research` with two or more tickers for those analyses.
- `financial_calculation` runs one registered calculation per plan. Multiple
  calculations require multiple plans or separate API calls; each plan is
  deterministic and auditable.
- Research findings are deterministic, evidence-backed statements and neutral
  or gated relative observations; they are not absolute strength/risk ratings,
  forecasts or investment advice. Negative profitability or negative interest
  coverage is not labelled a strength merely because it is higher than a peer.
- `equity_multiplier` is available in single-company analyzer output but is not
  part of the Stock Comparison / comparison-mode metric set; comparison
  templates and docs list it only for single-company analysis.
- Licensing metadata is recorded only as supplied; unknown status remains
  unknown. Users are responsible for ensuring they have the rights to process
  and share supplied datasets. Reports do not redistribute source datasets.
