# Stock Comparison - Data Schema

This document describes every supported input and the structured output
contract for the Stock Comparison Skill. All data is user-supplied and local;
nothing in this schema implies network retrieval or redistribution rights.

## 1. Comparison configuration (CLI)

`python skills/stock-comparison/scripts/compare.py --config comparison.json`

```json
{
  "companies": ["AAA", "0700.HK"],
  "mode": "auto",
  "period": "FY2025",
  "comparison_currency": "USD",
  "risk_free_rate": 0.04,
  "options": {
    "use_adjusted_close": false,
    "annualization_periods": 252
  },
  "financial_data": {
    "AAA": "aaa_normalized.json",
    "0700.HK": "700_financials.xlsx"
  },
  "market_data": {
    "snapshots": "snapshots.csv",
    "prices": {
      "AAA": "aaa_prices.csv",
      "0700.HK": "700_prices.csv"
    },
    "benchmarks": {
      "AAA": "spy_prices.csv"
    },
    "fx_rates": [
      {
        "source_currency": "HKD",
        "target_currency": "USD",
        "rate": 0.128,
        "rate_date": "2025-12-31",
        "source": "user-supplied rate"
      }
    ],
    "risk_free_rate": 0.04,
    "licensing": [
      {
        "scope": "price_history",
        "ticker": "AAA",
        "source_name": "local research export",
        "license_name": "internal use",
        "usage_scope": "research",
        "redistribution_allowed": false,
        "commercial_use_allowed": null,
        "license_verified": true
      }
    ]
  },
  "licensing": [],
  "format": "json",
  "output": null
}
```

- Allowed top-level keys: `companies` (required), `financial_data`,
  `market_data`, `mode`, `period`, `comparison_currency`, `risk_free_rate`,
  `options`, `format`, `output`, `licensing`. Unknown keys are rejected.
- Relative paths inside the config are resolved against the config file's
  directory. Inline JSON strings and Python objects are also accepted in the
  Python API.
- `companies` accepts ticker strings or objects `{"ticker": ..., "market":
  "US"|"HK", "name": ...}`. At least two unique companies are required.
- `mode`: `auto` (default), `fundamentals`, `historical_performance`
  (`performance` is accepted as an alias).
- `options`: only `use_adjusted_close` (boolean) and `annualization_periods`
  (positive integer, default 252) are supported.
- `comparison_currency`: optional USD/HKD/CNY target for comparing currency
  amounts across companies. Ratios and price returns are not converted.

## 2. Financial data sources

`financial_data` maps each company ticker (or original ticker) to one of:

1. **File path**: PDF, XLSX/XLSM, CSV or JSON, passed unchanged to the
   Financial Statement Analyzer. The analyzer extracts consolidated statements,
   detects accounting standards and reporting currency, normalizes fields,
   validates identities and computes ratios and trends.
2. **Normalized payload** (dict with a `statements` object and optional
   `company` / `periods`): the Financial Statement Analyzer normalizes and
   scores it through its standard pipeline.

```json
{
  "company": {
    "name": "Alpha Demo Inc.",
    "accounting_standard": "US GAAP",
    "reporting_currency": "USD"
  },
  "periods": [
    {"id": "FY2025", "fiscal_year": 2025, "period_type": "annual", "end_date": "2025-12-31", "is_calendar_year": true}
  ],
  "statements": {
    "income_statement": {"currency": "USD", "fields": {"revenue": {"values": {"FY2025": 1000}}}},
    "balance_sheet": {"currency": "USD", "fields": {"total_assets": {"values": {"FY2025": 1000}}}},
    "cash_flow": {"currency": "USD", "fields": {"operating_cash_flow": {"values": {"FY2025": 180}}}}
  }
}
```

3. **Completed Financial Statement Analyzer result** (dict containing
   `statements`, `ratios`, `company`, `periods`): used directly without
   re-analysis. Ticker metadata must match the requested company, otherwise a
   `ticker_mismatch` validation error is raised.

The Financial Statement Analyzer requires positive revenue for margins and
positive equity for ROE/debt-to-equity; non-positive values are skipped with
reasons rather than forced into ratios.

Period objects carry `period_type` (`annual`, `half_year`, `quarter`,
`nine_months`). Flow-denominated valuation multiples (`pe_ratio`,
`earnings_yield`, `ps_ratio`, `ev_ebitda`) require `period_type="annual"` and
are `skipped` with a reason for interim or unknown period types; reported EPS,
book equity, market capitalization and enterprise value remain available with
the period and date-mixing conventions recorded. A field entry in a normalized
payload may include `"incomplete": true` and `"missing_components": [...]` (for
example a partially derived `total_debt`); the adapter preserves those flags so
enterprise value, EV/EBITDA and debt ratios are marked `incomplete` rather than
treated as fully verified.

## 3. Market snapshots

A snapshot is one record per company. `market_data.snapshots` accepts:

- CSV / XLSX / JSON path containing one row per company;
- list of snapshot objects;
- single snapshot object;
- mapping `{ticker: snapshot_object}`.

### Snapshot fields

| Canonical field | Required | Aliases (case-insensitive) | Notes |
|---|---|---|---|
| ticker | yes | ticker, symbol, code, stock_code, ticker_symbol | Normalized (US/HK rules); must match the requested company |
| observation_date | yes | observation_date, as_of_date, as_of, date | `YYYY-MM-DD` (also `YYYY/MM/DD`, `YYYYMMDD`) |
| price | yes | price, stock_price, last_price, close | Strictly positive; share price in trading currency |
| currency | yes | currency, trading_currency, price_currency | USD, HKD or CNY (RMB alias) |
| shares_outstanding | yes for market cap, P/B, P/S, EV | shares_outstanding, shares, shares_issued | Strictly positive; same snapshot date as price |
| source | recommended | source, data_source | Missing source is recorded as `unknown` |
| company_name | recommended | company_name, company, name, issuer | Display only |
| market | recommended | market, exchange, listing_market | US or HK; mismatch with ticker gives a warning |
| share_class | recommended | share_class, share_type, class | Recorded; multiple classes are not aggregated automatically |
| data_timestamp | recommended | data_timestamp, timestamp, retrieved_at | Provenance only; not used in calculations |
| market_cap | optional | market_cap, market_capitalization | Cross-checked against price x shares (0.5% tolerance); computed value is used |
| forward_eps | optional | forward_eps, forecast_eps | Required for forward P/E; non-positive values skip forward P/E |
| forward_eps_period, forward_eps_source | optional | forward_eps_period, forward_eps_source | Recorded with forward P/E; source defaults to `unknown` |
| exchange_rate, exchange_rate_to, exchange_rate_date, exchange_rate_source | optional | exchange_rate, exchange_rate_to, exchange_rate_date, exchange_rate_source | Snapshot-level manual FX record; requires all four fields (source falls back to snapshot source) or it is ignored with a warning |
| licensing fields | optional | see section 6 | Captured per snapshot |

Chinese column aliases are supported for common headers (ticker, company, date,
price, currency, shares, source, market cap, forward EPS, FX fields, licensing).

Missing required fields or invalid values make that company's valuation metrics
`invalid_input` with explicit reasons; other companies continue to be analyzed.
Missing optional fields never fail the snapshot; affected metrics are skipped.

## 4. Historical price data

`market_data.prices` maps each company ticker to one of:

- a CSV/XLSX/JSON path;
- a list of row dictionaries;
- a wrapper object `{"rows": [...], "source": "...", "currency": "USD",
  "adjustment_method": "...", "licensing": {...}}`.

`market_data.benchmarks` maps a company ticker to the same accepted forms for
its benchmark price series.

### Price row fields

| Canonical field | Required | Aliases | Notes |
|---|---|---|---|
| date | yes | date, trade_date, trading_date, obs_date | `YYYY-MM-DD` (also `YYYY/MM/DD`, `YYYYMMDD`) |
| ticker | yes (or filled from mapping key) | ticker, symbol, code, stock_code | Must normalize to the requested company; inconsistent rows invalidate the series |
| close | yes | close, close_price, closing_price, price | Strictly positive; used by default |
| adjusted_close | optional | adjusted_close, adj_close, adj close, adjclose | Used only with `options.use_adjusted_close=true` |
| open, high, low | optional | open, high, low | Validated if present; invalid values give warnings |
| volume | optional | volume, vol | Validated if present; invalid values give warnings |
| currency | optional | currency, trading_currency, price_currency | Required to be consistent; defaults to the snapshot trading currency when available |
| source | optional | source, data_source, vendor | Recorded; multiple distinct values are summarized as `mixed` |
| adjustment_method | optional | adjustment_method, adjusted_method, adjustment | Documented method for adjusted close |
| licensing fields | optional | see section 6 | Captured from wrapper or rows |

Handling rules:

- Unsorted rows are sorted by date with a warning.
- Identical duplicate dates are deduplicated with a warning; conflicting
  duplicates produce `conflicting_duplicate_date` (`invalid_input`).
- Missing close prices are omitted from calculations with a warning; no
  forward-fill or interpolation is applied.
- Non-positive close or adjusted close, unparseable numbers/dates, invalid
  tickers and mixed currencies mark the series `invalid_input`.
- A ticker column is optional for benchmarks; when absent the benchmark is
  labelled from wrapper metadata or `BENCHMARK`.

## 5. FX rate records

`market_data.fx_rates` is a list of manual records:

| Field | Required | Meaning |
|---|---|---|
| source_currency (aliases: from_currency, from) | yes | Currency being converted from (USD/HKD/CNY/RMB) |
| target_currency (aliases: to_currency, to) | yes | Currency being converted to; must differ from source |
| rate | yes | Strictly positive finite number: 1 source_currency = rate target_currency |
| rate_date (alias: date) | yes | Date the rate applies to (`YYYY-MM-DD`) |
| source (alias: rate_source) | yes | Where the rate came from (for example `"user-supplied rate"`) |

No inverse rate is derived automatically; supply a reversed record if needed.
Multiple records for the same directed pair are allowed with different dates;
the latest rate date is used and recorded. Conflicting rates for the same pair
and date raise `conflicting_fx_rates`. Identical duplicates are deduplicated.

## 6. Licensing metadata

Fields (all optional):

`source_name`, `source_url`, `license_name`, `usage_scope`,
`redistribution_allowed`, `commercial_use_allowed`, `license_verified`.

Provide them inside a snapshot row, inside a price wrapper/row, nested under a
`licensing` key, or at `market_data.licensing` (object or list of objects with
optional `scope` and `ticker`). Values are preserved as supplied; any field not
supplied is reported as `unknown` (JSON `null`). The Skill never infers
redistribution rights from a provider name.

## 7. Output JSON

Top-level object:

```json
{
  "schema_version": "1.0",
  "skill": {"name": "stock-comparison", "version": "1.0.0"},
  "status": "ok",
  "generated_at": "2026-12-19T12:00:00Z",
  "mode": "fundamentals_and_historical_performance",
  "analysis_scope": {"fundamentals": true, "valuation": true, "historical_performance": true, "risk": true},
  "options": {"balance_basis": "average", "use_adjusted_close": false, "annualization_periods": 252, "comparison_currency": "USD", "risk_free_rate": 0.04, "requested_period": null},
  "companies": [...],
  "markets": {"AAA": "US", "0700.HK": "HK"},
  "reporting_periods": {...},
  "data_sources": {...},
  "financial_metrics": {...},
  "financial_comparisons": {...},
  "valuation_metrics": {...},
  "valuation_comparisons": {...},
  "historical_performance_metrics": {...},
  "historical_comparisons": {...},
  "risk_metrics": {...},
  "risk_comparisons": {...},
  "comparison_results": {"key_differences": [...], "summary": {...}},
  "warnings": [...],
  "missing_data": [...],
  "validation": {"issues": [...], "summary": {"error": 0, "warning": 0, "info": 0, "total": 0}},
  "limitations": [...],
  "calculation_assumptions": [...],
  "licensing": {"notice": "...", "metadata": [...]},
  "capabilities": {...}
}
```

### Metric entry

```json
{
  "status": "computed",
  "value": 0.45,
  "reason": null,
  "display": "percent",
  "currency": null,
  "formula": "Gross margin = (Revenue - Cost of goods sold) / Revenue",
  "inputs": {"revenue": 1000.0, "cost_of_goods_sold": 550.0},
  "input_fields": ["revenue", "cost_of_revenue"],
  "periods_used": ["FY2025"],
  "basis": null,
  "calculator": "gross_margin",
  "method": "calculator",
  "convention": "...",
  "sources": [...],
  "conversion": null,
  "assumptions": [...],
  "limitations": [],
  "unit": "ratio"
}
```

Statuses:

| Status | Meaning |
|---|---|
| `computed` | Value computed from complete, compatible inputs |
| `skipped` | Not computed (missing input, not meaningful such as negative EPS P/E, optional data absent, zero volatility Sharpe); `reason` mandatory |
| `incomplete` | Partial data prevents a safe calculation (for example enterprise value with missing or partially derived total debt); `reason` mandatory |
| `not_comparable` | Values exist but accounting basis, period alignment, accounting comparability or currency prevents a valid comparison; `reason` mandatory |
| `invalid_input` | Input failed validation (ticker mismatch, non-positive price, mixed currency, malformed date); `reason` mandatory |

`display` is `percent` (decimal stored, e.g. 0.45 = 45%), `multiple`
(`1.52x`), `number` (unitless, e.g. beta/Sharpe) or `currency`. `unit` is
`ratio`, `multiple`, `number`, `currency` or `currency_per_share`. Derived
fundamental entries include `sources` records for each statement input field
(statement, field, period, raw label/value, page or sheet, mapping method);
risk beta/correlation entries include the relevant price-series and benchmark
sources.

### Comparison row

```json
{
  "metric": "gross_margin",
  "label": "Gross margin",
  "category": "profitability",
  "display": "percent",
  "unit": "ratio",
  "status": "computed",
  "complete": true,
  "reason": null,
  "values": {"AAA": 0.45, "0700.HK": 0.53},
  "comparison_values": {},
  "comparison_currency": null,
  "currencies": {"AAA": null, "0700.HK": null},
  "conversions": {},
  "differences": {
    "0700.HK": {"base_company": "AAA", "absolute": 0.08, "relative": 0.1778, "relative_note": null, "values_used": "original"}
  },
  "comparison": {
    "base_company": "AAA",
    "comparable": true,
    "currency_comparable": true,
    "accounting_comparable": false,
    "basis_comparable": true,
    "periods_aligned": true,
    "computed_companies": ["AAA", "0700.HK"]
  },
  "periods": {"AAA": "FY2025", "0700.HK": "FY2025"},
  "caveats": ["Accounting standards differ (AAA=US GAAP, 0700.HK=HKFRS); ..."],
  "company_status": {"AAA": {"status": "computed", "reason": null, "...": "..."}}
}
```

For currency metrics (`revenue`, `operating_cash_flow`, `free_cash_flow`,
`market_cap`, `eps`, `enterprise_value`), `values` holds original-currency
amounts. When `comparison_currency` is supplied and FX records convert every
computed company, `comparison_values` holds converted amounts, `conversions`
records each conversion and `differences` use converted values. Without a
common currency or `comparison_currency`, the row is `not_comparable` with a
reason, while original values remain visible.

### Missing data record

```json
{
  "ticker": "0700.HK",
  "scope": "financial_statement",
  "statement": "balance_sheet",
  "field": "inventory",
  "period": "FY2025",
  "reason": "...",
  "upstream": "financial_statement_analyzer"
}
```

`scope` is one of `financial_statements`, `financial_statement`,
`market_snapshot`, `price_history`, `fundamental_metric`, `valuation_metric`,
`historical_metric`, `risk_metric` or `fx`.

## 8. Preparing your own files

- **CSV**: one header row; delimiters comma, semicolon or tab; UTF-8 (or
  GB18030); blank lines ignored. Example price CSV:

```csv
Date,Ticker,Open,High,Low,Close,Adjusted Close,Volume,Currency,Source
2025-01-02,AAA,29.5,30.4,29.2,30.0,29.8,1000000,USD,local export
2025-01-03,AAA,30.0,31.2,29.9,31.0,30.8,1200000,USD,local export
```

- **Excel**: one table per workbook (first non-empty worksheet is read); first
  non-empty row is the header; one record per row. Legacy `.xls` is not
  supported - save as `.xlsx` or CSV.
- **JSON**: list of objects, `{"rows": [...]}` / `{"records": [...]}` wrapper
  with optional `source`/`currency` metadata, or a ticker-keyed mapping for
  snapshots.
