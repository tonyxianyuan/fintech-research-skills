---
name: stock-comparison
description: Offline comparison of two or more US-listed and Hong Kong-listed companies (for example AAPL vs 0700.HK, NVIDIA vs 1810.HK) using user-supplied local financial statements, market snapshots, historical price series, optional benchmarks and manual FX rates. Reuses the Financial Statement Analyzer and Financial Calculator to compare profitability, liquidity, leverage, cash flow and efficiency, compute valuation metrics (market cap, EPS, P/E trailing and forward, P/B, P/S, earnings yield, EV, EV/EBITDA), analyze historical price returns, volatility, maximum drawdown, Sharpe ratio, correlation and beta, and produce structured JSON and Markdown reports. Use when the user asks to compare stocks, build a peer comparison, evaluate cross-market US/HK companies, compare valuation multiples or calculate risk statistics from local CSV, Excel or JSON market data. Never fetches market data, never fabricates forecasts and never converts currencies without explicit user-supplied FX rates.
---

# Stock Comparison

## What this skill does

Compares two or more publicly listed companies using only user-supplied
local data and produces a traceable JSON result and a 12-section Markdown
report. Python performs every calculation; the assistant interprets requests,
selects the mode and explains the structured result in natural language.

The Skill lives under `skills/stock-comparison/`:

- `scripts/stock_comparison/` - independently importable Python package
- `scripts/compare.py` - command-line entry point (JSON or Markdown output)
- `references/` - data schema, valuation conventions, comparison methods, data usage
- `assets/comparison_report_template.md` - Markdown report skeleton (12 sections)
- `agents/ui_metadata.yaml` - display metadata

It integrates with the existing Skills and does not duplicate them:

- **Financial Statement Analyzer** extracts, normalizes, validates and computes
  ratios and trends from PDF, Excel, CSV or JSON financial statements.
- **Financial Calculator** executes registered calculations (`gross_margin`,
  `operating_margin`, `net_margin`, `roa`, `roe`, `current_ratio`,
  `quick_ratio`, `cash_ratio`, `debt_to_equity`, `debt_to_assets`,
  `interest_coverage`, `pe_ratio`, `pb_ratio`, `ps_ratio`, `ev_ebitda`,
  `sharpe_ratio`, `beta`).

Operating constraints: no network access, no market data APIs, no scraping, no
automatic market data downloads, no bundled copyrighted datasets and no LLM
calls inside the Python package.

## When to use this skill

Use it when the user asks to:

- compare two or more companies side by side (US vs US, HK vs HK or cross-market
  US vs HK), for example Apple vs Tencent or NVIDIA vs Xiaomi;
- compare financial performance from local annual reports or normalized
  financial data: revenue and growth, margins, ROA, ROE, liquidity, leverage,
  cash flow and efficiency;
- compare valuation: market capitalization, EPS, trailing or forward P/E, P/B,
  P/S, earnings yield, enterprise value and EV/EBITDA;
- analyze historical stock performance from local CSV/Excel/JSON price files:
  cumulative and annualized returns, volatility, maximum drawdown, Sharpe ratio,
  correlation and beta against a supplied benchmark;
- produce a structured JSON result or a Markdown comparison report for further
  analysis or for the future Financial Research Assistant.

Do **not** use it to fetch live prices, download filings, scrape HKEX or SEC
websites, generate earnings forecasts, give investment advice or convert
currencies without an explicit user-supplied FX record.

## Workflow

1. **Confirm the mode and inputs.** Decide between `fundamentals` (financial
   statements plus optional market snapshots for valuation), `historical_performance`
   (price series, optional benchmarks and risk-free rate) or `auto` (run whatever
   data is supplied). Never require financial statements for a pure price
   analysis and never require price history for a pure fundamental comparison.
2. **Prepare local data.** Financial statements can be passed directly to the
   Financial Statement Analyzer (PDF/XLSX/CSV/JSON) or as a pre-normalized
   payload or completed analyzer result. Market snapshots and price history can
   be CSV, XLSX, JSON or Python lists of records. Supply FX rates manually when
   prices and statements use different currencies. See `references/data_schema.md`.
3. **Run the comparison deterministically.** Prefer the CLI for one-off files
   and the Python API for composition. Read `warnings`, `validation`,
   `missing_data`, `reporting_periods` and metric `status` fields before
   interpreting any number.
4. **Explain, do not recompute.** Quote values from the JSON, distinguish facts
   (reported data), calculations (deterministic metrics) and interpretation
   prompts (neutral trade-off framing, not advice). Report skipped, incomplete,
   not comparable and invalid metrics with their reasons. Never fill gaps by
   hand or assume a missing ratio is zero.
5. **Respect data usage.** Market data must be provided by the user, licensing
   metadata is recorded as supplied (unknown stays unknown), and generated
   reports do not redistribute raw source datasets. See `references/data_usage.md`.

## Input data

Three data categories are supported; each is optional depending on the mode:

- **Financial statements**: PDF, XLSX, CSV, JSON, normalized Financial Statement
  Analyzer payloads or completed analyzer results. Parsed and normalized by the
  Financial Statement Analyzer, never by a second parser.
- **Market snapshots**: ticker, observation date, share price, trading currency,
  shares outstanding, share class, source and data timestamp, plus optional
  company name, market, market capitalization and forward EPS forecast. Used for
  market capitalization and valuation multiples.
- **Historical price data**: date, ticker and close are the minimum required
  fields; open, high, low, adjusted close, volume, currency and source are
  optional. Adjusted close is used only when explicitly requested.
- **FX rates (optional, manual)**: `source_currency`, `target_currency`, `rate`,
  `rate_date` and `source`, always meaning `1 source_currency = rate target_currency`.
- **Benchmarks (optional)**: price series per company used for beta; correlation
  between companies is computed without a benchmark.

Ticker normalization: US tickers are upper-case symbols (`AAPL`, `BRK.B`); Hong
Kong tickers normalize to four digits plus `.HK` (`700.HK`, `00700.HK`,
`0700.HK`, or a bare code with `market="HK"` all become `0700.HK`). Bare numeric
codes without exchange context are rejected as ambiguous. Original tickers are
preserved.

## Comparison modes

| Mode | Required inputs | Outputs |
|---|---|---|
| `fundamentals` | `financial_data`; optional `market_data.snapshots` and `fx_rates` | Financial performance, profitability, liquidity, leverage, cash flow, efficiency, valuation metrics and comparisons |
| `historical_performance` | `market_data.prices` (mapping ticker to local rows/path) | Historical returns, relative performance, volatility, maximum drawdown, Sharpe ratio, pairwise correlation, optional beta |
| `auto` (default) | Either or both of the above | Runs the modes supported by the supplied data |

A mode that is explicitly requested without its required data raises a
structured validation error. Data supplied for a mode that is not run is
ignored with an explicit warning.

## Running the comparison

### Command line

```bash
# JSON result to stdout
python skills/stock-comparison/scripts/compare.py --config comparison.json

# Markdown report to a file
python skills/stock-comparison/scripts/compare.py \
  --config comparison.json --format markdown --output report.md

# Sample with synthetic datasets (all data is synthetic, no real market data)
python skills/stock-comparison/scripts/compare.py \
  --config examples/stock-comparison/comparison_config.json --format markdown
```

Exit codes: `0` success, `1` configuration/validation/comparison error printed as
`{"ok": false, "error": {"type", "code", "message", "hint", "details"}}`, `2`
command-line usage error from argparse. With `--output` (or `output` in the
config), success prints `{"ok": true, "format": ..., "output": ...}`. Relative
paths inside the config are resolved against the config file's directory.

### Python API

```python
from stock_comparison import StockComparator, build_markdown

comparator = StockComparator()
result = comparator.compare(
    companies=["AAPL", "0700.HK"],
    financial_data={
        "AAPL": "aapl_normalized.json",
        "0700.HK": "tencent_normalized.json",
    },
    market_data={
        "snapshots": "snapshots.csv",
        "fx_rates": [
            {
                "source_currency": "HKD",
                "target_currency": "USD",
                "rate": 0.128,
                "rate_date": "2025-12-31",
                "source": "user-supplied rate",
            }
        ],
    },
    mode="fundamentals",
    comparison_currency="USD",
)
print(result["valuation_comparisons"]["pe_ratio"]["values"])
markdown = build_markdown(result)
```

```python
# Historical performance only (no financial statements required)
result = StockComparator().compare(
    companies=["AAPL", "0700.HK"],
    market_data={
        "prices": {"AAPL": "aapl_prices.csv", "0700.HK": "0700_prices.csv"},
        "benchmarks": {"AAPL": "spy_prices.csv"},
        "risk_free_rate": 0.04,
    },
    mode="historical_performance",
    options={"annualization_periods": 252},
)
```

The package is importable directly with `skills/stock-comparison/scripts` on
`PYTHONPATH` and works without an LLM. Errors are typed `StockComparisonError`
subclasses (`InputValidationError`, `DataLoadError`) with structured `to_dict()`.

### Machine-readable catalog

`get_capabilities()`, `list_metrics(group=None)` and `describe_metric(name)`
expose supported modes, formats, currencies, statuses, metric units, methods
and neutral interpretation prompts for downstream Skills without running a
comparison.

## Output contract

JSON top-level keys:

| Key | Content |
|---|---|
| `schema_version`, `skill`, `status`, `generated_at`, `mode` | Result metadata and effective mode (`fundamentals`, `historical_performance`, `fundamentals_and_historical_performance`) |
| `analysis_scope` | Booleans for `fundamentals`, `valuation`, `historical_performance`, `risk` |
| `companies` | Normalized ticker, original ticker, name, market, share class, accounting standard, reporting currency/unit, periods, data availability |
| `markets`, `reporting_periods` | Market map; period alignment status, selected period, per-company periods and fiscal-year-end alignment |
| `data_sources` | Financial statement, snapshot, price, benchmark sources and FX rate records |
| `financial_metrics`, `financial_comparisons` | Per-company fundamental entries; comparison rows grouped by profitability, liquidity, leverage, cash_flow, efficiency |
| `valuation_metrics`, `valuation_comparisons` | Per-company valuation entries and comparison rows |
| `historical_performance_metrics`, `historical_comparisons` | Per-company historical return entries; comparison rows and relative performance over common dates |
| `risk_metrics`, `risk_comparisons` | Per-company risk entries; comparison rows and pairwise correlations |
| `comparison_results` | `key_differences` (material factual differences with neutral prompts) and status summaries |
| `warnings`, `missing_data`, `validation` | String warnings, structured missing-data records, validation issues and counts |
| `limitations`, `calculation_assumptions` | Limitations (including upstream Financial Statement Analyzer limitations) and conventions |
| `licensing` | Licensing metadata records and user-responsibility notice |
| `capabilities` | Capability summary for downstream integration |

Every metric entry has `status` (`computed`, `skipped`, `incomplete`,
`not_comparable`, `invalid_input`), `value`, `reason` (mandatory when not
computed), `display`, `formula`, `inputs`, `periods_used`, `sources`,
`calculator`, `method`, `conversion` (when FX conversion occurred) and any
conventions or assumptions.

Every comparison row has `metric`, `status`, `complete`, `reason`, `values`,
`comparison_values`, `differences`, `comparison` flags (accounting, basis,
currency, period comparability), `caveats` and `company_status`. Differences
are computed only for aligned periods, compatible accounting bases and
compatible currencies; otherwise the row is `not_comparable` with a reason.

The Markdown report follows `assets/comparison_report_template.md` and always
contains sections 1, 2, 10, 11 and 12; sections 3-7 appear only for fundamental
mode, sections 8-9 only when historical price data produced results. The report
labels factual observations, deterministic calculations and analytical prompts
separately, states that it is not investment advice, and never contains
investment recommendations.

## Valuation, currency and FX conventions

- Market capitalization = snapshot share price x snapshot shares outstanding
  (same snapshot; a provided `market_cap` is cross-checked, never substituted).
- Trailing P/E uses reported basic EPS of the aligned annual period only;
  interim or partial periods are skipped because they are not annualized and
  TTM earnings are not constructed. Forward P/E is computed only from an
  explicit `forward_eps` supplied with the snapshot (interpreted as an annual
  forecast in the reporting currency).
- Earnings yield = annual basic EPS / share price; P/B uses equity attributable
  to owners when available else total equity divided by snapshot shares; P/S
  uses annual reporting-period revenue divided by snapshot shares and is
  skipped for non-annual periods.
- Enterprise value = market capitalization + total debt - cash and cash
  equivalents. It is `incomplete` when total debt or cash is missing or when
  `total_debt` was derived from partial components. Debt ratios
  (`debt_to_equity`, `debt_to_assets`) are also marked `incomplete` when
  `total_debt` is partial, with the provisional value kept only as
  `provisional_value`.
- EV/EBITDA requires an annual period, reported operating income and a positive
  D&A magnitude from the same period and reporting currency; D&A is never
  assumed to be zero and negative D&A is rejected rather than silently
  subtracted. EV/EBITDA is skipped for non-annual periods because interim
  EBITDA is not annualized.
- Supported currencies: USD, HKD, CNY. Market prices are converted to the
  reporting currency only when an explicit FX record exists; every conversion
  records source currency, target currency, rate, rate date, rate source and
  direction. Missing FX yields a skipped metric with a reason.
- Currency-independent ratios are compared across markets when accounting
  bases are compatible; accounting standard differences and unknown standards
  are always flagged as caveats.

See `references/valuation_conventions.md`.

## Historical performance and risk conventions

- Close prices by default (price return; dividends excluded). Adjusted close is
  used only with `options={"use_adjusted_close": true}`; the documented
  adjustment method is recorded if supplied.
- Simple return `P_t / P_{t-1} - 1`; log return `ln(P_t / P_{t-1})`;
  cumulative return `last / first - 1`; annualized return
  `(1 + cumulative) ** (365.25 / calendar days) - 1`.
- Annualized volatility = sample standard deviation of periodic simple returns
  x `sqrt(annualization_periods)` (default 252; user-selectable convention).
- Maximum drawdown = maximum `1 - P_t / running peak` (positive fraction).
- Sharpe ratio = `(annualized return - risk_free_rate) / annualized volatility`
  via the Financial Calculator; skipped without a risk-free rate or with zero
  volatility.
- Correlation and beta align series on common observation dates and use
  local-currency simple returns; missing trading days, different market
  holidays and unsorted input are handled explicitly, never forward-filled.
- Cross-currency interpretation: historical comparison rows always carry a
  local-currency caveat, and differing or unknown trading currencies add an
  explicit caveat naming them and stating that FX effects are excluded. Relative
  performance records base/company currencies; beta and correlation note when
  company, peer or benchmark currencies differ or are unknown; risk rows carry a
  currency caveat when computed series use different or unknown currencies.
- Missing prices are omitted with a warning; duplicate identical dates are
  deduplicated with a warning; conflicting duplicates, non-positive prices,
  invalid dates and mixed currencies make the series `invalid_input`.

See `references/comparison_methods.md`.

## Data quality, provenance and licensing

- Validation never repairs or fabricates data. Missing values stay `None`
  with statuses and reasons; upstream Financial Statement Analyzer warnings,
  missing-data records, failed validation checks and limitations are preserved.
- Every source is recorded: financial statement file/format/SHA-256 or payload
  type, page/sheet provenance for statement fields, snapshot source and
  timestamp, price file/source/currency, benchmark source and FX records.
- Copied ratio and growth entries include `sources` built from the underlying
  statement fields (statement, field, period, raw label/value, page/sheet,
  mapping method); beta and correlation include the company price-series
  sources alongside benchmark sources. Missing provenance is recorded as
  `unavailable`, never fabricated.
- Licensing metadata fields: `source_name`, `source_url`, `license_name`,
  `usage_scope`, `redistribution_allowed`, `commercial_use_allowed`,
  `license_verified`. Values are recorded as supplied; unknown stays unknown
  and no redistribution right is inferred from a provider name.
- Users are responsible for having the rights to process and share supplied
  data. Raw datasets stay local and are not redistributed with reports.

See `references/data_usage.md`.

## References

- `references/data_schema.md` - input configuration, snapshot and price column
  schemas, FX and licensing records, output JSON schema and statuses.
- `references/valuation_conventions.md` - valuation definitions, FX conversion
  rules, share-count and period-date conventions.
- `references/comparison_methods.md` - fundamental metric definitions,
  comparison status logic, materiality screens, return and risk formulas,
  cross-market caveats.
- `references/data_usage.md` - offline architecture, supported local formats,
  licensing metadata, user responsibilities and synthetic samples.
- `assets/comparison_report_template.md` - 12-section Markdown report skeleton.

## Limitations

- Offline only: market data, FX rates, benchmarks and forecasts must be
  supplied by the user; nothing is fetched, verified against live sources or
  reconciled with filings APIs.
- Fundamental analysis inherits all Financial Statement Analyzer limitations
  (consolidated primary statements only, no FX conversion inside the analyzer,
  average-balance ratios skipped without prior comparable balances, lease
  liabilities excluded from total debt, CAS baseline coverage).
- No accounting standard conversion is performed; US GAAP and IFRS/HKFRS
  measurement differences are flagged, not adjusted.
- `equity_multiplier` is computed by the Financial Statement Analyzer for
  single-company analysis but is intentionally excluded from comparison-mode
  metrics and registry metadata; no comparison formula is implemented for it.
- Reporting periods must align (same period id) for cross-company financial
  comparisons; different fiscal year ends are flagged, and mismatched periods
  yield `not_comparable` rows. Flow-denominated valuation multiples
  (`pe_ratio`, `earnings_yield`, `ps_ratio`, `ev_ebitda`) require annual
  periods; interim statements show reported EPS/P/B/EV but skip those multiples
  instead of annualizing or constructing TTM figures.
- Market capitalization uses snapshot price and snapshot shares outstanding;
  book values, revenue and EPS come from the aligned reporting period, so mixed
  measurement dates are recorded in conventions and caveats. Diluted EPS,
  TTM earnings/revenue/EBITDA construction, share classes and non-controlling
  interests are not derived or adjusted.
- Enterprise value excludes short-term investments and lease liabilities and is
  skipped as `incomplete` when debt or cash data is missing or partial.
- Historical returns use local trading currencies; cross-currency returns are
  not translated and relative performance across currencies excludes FX effects.
- Volatility, drawdown, correlation, Sharpe and beta are historical sample
  statistics over the supplied window and do not predict future outcomes.
- Materiality screens for Key Differences are deterministic thresholds; they
  prioritize attention and are not judgments about investment quality.
- The Skill does not implement Phase 4 (Financial Research Assistant), agent
  orchestration, live data retrieval or portfolio optimization.
