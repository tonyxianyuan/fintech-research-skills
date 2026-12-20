# Task Types

The Financial Research Assistant executes five deterministic research task
types. A plan selects exactly one task type; capabilities are chosen by the
planner from the task type and optional `analysis` flags. No task type fetches
data, invokes an LLM or runs arbitrary code.

## 1. financial_calculation

Purpose: run one registered Financial Calculator calculation (for example
WACC, CAPM, NPV, IRR, payback-style TVM work, DCF, DDM, bond metrics or a
financial ratio bundle).

Required inputs:

- `calculation`: a registered calculation name from
  `financial_calculator.Calculator.list_calculations()`.
- `inputs`: a JSON object containing every required parameter for that
  calculation (for example WACC needs `equity_value`, `debt_value`,
  `cost_of_equity`, `cost_of_debt`, `tax_rate`).

Optional inputs: `rate_unit` (`decimal` default or `percent`), `output`,
`licensing`.

Capability: `calculate_financial_metric` (Financial Calculator).

Example plan:

```json
{
  "request_id": "wacc-001",
  "task_type": "financial_calculation",
  "calculation": "wacc",
  "inputs": {
    "equity_value": 500,
    "debt_value": 300,
    "cost_of_equity": 0.10,
    "cost_of_debt": 0.06,
    "tax_rate": 0.25
  },
  "output": {"format": "json", "language": "en"}
}
```

Result module: `results.financial_calculation` contains the Financial
Calculator envelope (`calculation`, `inputs`, `result`, `units`, `formula`,
`assumptions`). Numeric outputs become `calculated_metric` evidence records
and the primary output (or first numeric output when no primary is defined)
becomes a supported calculation finding.

Status behavior: missing `calculation`, `inputs` or required parameters yield
`needs_input` with dotted missing fields (`inputs.equity_value`); unknown
calculation names, unknown parameters or non-finite numbers fail plan
validation; calculator domain errors (for example non-positive capital base)
return `failed` with the structured upstream error.

## 2. company_analysis

Purpose: analyze one company's financial statements through the Financial
Statement Analyzer.

Required inputs: exactly one company object with a valid `ticker` and a
`financial_report`. `financial_report` may be:

- a local file path (`.pdf`, `.xlsx`, `.csv`, `.json`), resolved against the
  base directory and confined to it;
- a normalized Financial Statement Analyzer JSON payload (object with a
  `statements` key), normalized through the analyzer;
- a completed analyzer result (object with statements, ratios, company and
  periods; unchanged result preserved except ticker consistency check).

Optional inputs: `analysis` flags for `profitability`, `liquidity`, `leverage`,
`cash_flow`, `efficiency` (all true by default), `period` (must exist in the
analyzer result), company `name` and `market` (`US` or `HK`), `output`,
`licensing`.

Capability: `analyze_financial_statements` (Financial Statement Analyzer via
the public adapter).

Example plan:

```json
{
  "task_type": "company_analysis",
  "companies": [
    {"ticker": "AAA", "name": "Alpha Demo Inc.", "financial_report": "data/aaa_financials.json"}
  ],
  "output": {"format": "markdown", "language": "en"}
}
```

Result module: `results.financial_analysis` contains the selected period and
categories plus `companies[ticker]` with the complete Financial Statement
Analyzer result (statements, ratios, trends, observations, validation,
missing data, warnings, limitations and document metadata). Metrics registered
as evidence cover revenue, revenue growth and the ratios in the selected
categories. Missing or skipped ratios become limited findings; incomplete
`total_debt` marks `debt_to_equity` and `debt_to_assets` as `incomplete`.

Single-company analysis deliberately does not include valuation or historical
performance: Stock Comparison requires at least two companies, and the
assistant does not reimplement its formulas. Use `company_comparison` or
`comprehensive_research` with two or more companies for market-based metrics.

## 3. company_comparison

Purpose: compare two or more US-listed and/or Hong Kong-listed companies using
user-supplied financial statements, optional market snapshots, manual FX rates
and optional price histories.

Required inputs: at least two distinct companies. Financial reports are
required for companies when fundamental or valuation analysis is requested
(the default when reports exist). `market_data.snapshots` is required for
valuation; `market_data.prices` (mapping of ticker to local price rows or
path) is required for historical/risk modules.

Optional inputs: `analysis` flags (`profitability`, `liquidity`, `leverage`,
`cash_flow`, `efficiency`, `valuation`, `historical_performance`, `risk`),
`market_data` (`snapshots`, `prices`, `benchmarks`, `fx_rates`,
`risk_free_rate`, `licensing`), `period`, `comparison_currency` (`USD`,
`HKD`, `CNY`), `risk_free_rate`, `options` (`use_adjusted_close`,
`annualization_periods`), `output`, `licensing`.

Capabilities: `compare_companies` (financial fundamentals and, only when
requested, valuation through Stock Comparison) and
`analyze_historical_performance` (historical and risk through Stock
Comparison). Stock Comparison reuses the Financial Statement Analyzer and
Financial Calculator internally, so the assistant never duplicates their work;
each Stock Comparison call receives only the data needed for its modules.
When valuation is not requested, snapshots are recorded as `not_requested` and
no valuation-skip warning or snapshot missing-data record is emitted.

Default analysis flags when `analysis` is omitted are chosen from supplied
data to avoid spurious missing-module skips: fundamental categories are enabled
when all companies have financial reports; valuation is enabled when reports
and snapshots exist; historical performance and risk are enabled when every
company has a price series. If `analysis` is supplied explicitly, omitted keys
are treated as false.

Result modules: `financial_analysis`, `valuation_analysis`,
`historical_performance`, `risk_analysis` (whichever were requested and ready).

Partial execution example: a plan requests `profitability` and
`historical_performance`, supplies a report for one company and prices for
both. The historical module completes; the financial module is skipped with
`missing_inputs` naming the missing report; top-level status is `partial`;
completed historical evidence and findings are preserved.

## 4. historical_performance

Purpose: compare historical price performance and risk using local price
series only. Financial statements are not required or accepted for this task.

Required inputs: at least two companies and `market_data.prices` covering each
company (a mapping of ticker to a local CSV/XLSX/JSON path, list of rows or
JSON object with rows).

Optional inputs: `market_data.benchmarks` (per-company benchmark series
enables beta), `market_data.risk_free_rate` or top-level `risk_free_rate`
(enables Sharpe ratio), `options` (`use_adjusted_close`, default false;
`annualization_periods`, default 252), `analysis` flags
(`historical_performance`, `risk`; both true by default), `output`,
`licensing`.

Capability: `analyze_historical_performance` (Stock Comparison historical mode).

Result modules: `historical_performance` (cumulative and annualized returns,
relative performance) and `risk_analysis` (annualized volatility, maximum
drawdown, Sharpe ratio, beta, pairwise correlations). Missing benchmark data
only skips beta; missing risk-free rate only skips Sharpe; missing prices for
a company yields `needs_input` for the performance modules. Price rows lacking
currency fail validation; cross-currency return comparisons stay in local
currencies with explicit caveats.

## 5. comprehensive_research

Purpose: produce one coherent research result combining fundamental
comparison, valuation, historical performance and risk according to available
data.

Required inputs: at least two companies. Any combination of financial reports,
market snapshots, price histories, benchmarks, FX rates and risk-free rate may
be supplied. With `analysis` omitted, all modules supported by the supplied
data are enabled; with explicit `analysis` flags, exactly those modules are
requested and unavailable ones are reported as skipped modules with
`needs_input` details.

Capabilities: `compare_companies` and `analyze_historical_performance` as
needed. Upstream warnings, validation summaries, missing data, limitations,
provenance and licensing metadata from both Stock Comparison runs are merged
without duplicate records.

Example plan: see `examples/financial-research-assistant/comprehensive_research.json`.
