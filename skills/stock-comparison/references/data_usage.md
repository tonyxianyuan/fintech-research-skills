# Data Usage, Offline Architecture and Licensing

## 1. Offline-first architecture

The Stock Comparison Skill is designed for offline, reproducible research:

- No market data APIs, scraping, browser automation, SEC/HKEX downloads,
  Alpha Vantage, yfinance or other third-party data retrieval are used.
- The Python runtime makes no network requests. Only standard-library modules
  and the repository's own Skills are imported.
- All market data, FX rates, benchmarks and forecasts must be supplied by the
  user as local files or in-memory Python objects.
- Generated JSON and Markdown outputs contain calculated values, provenance
  references and metadata, not copies of raw market datasets.

Do not add automatic data download features to this Skill. If live market data
is needed, the assistant or user retrieves it separately, records its source
and date, checks usage rights, and supplies it as a local snapshot or price
file to this Skill.

## 2. Supported local inputs

| Data | Formats |
|---|---|
| Financial statements | PDF (text-based), XLSX/XLSM, CSV, JSON, normalized analyzer payload, completed analyzer result |
| Market snapshots | CSV, XLSX/XLSM, JSON, Python list/dict |
| Historical prices and benchmarks | CSV, XLSX/XLSM, JSON, Python list/dict |
| FX rates | Python list / JSON (in the config) |
| Licensing metadata | Fields in snapshot/price data, wrapper metadata, or `market_data.licensing` |

CSV files may be UTF-8 (with or without BOM) or GB18030; delimiters comma,
semicolon or tab. Legacy `.xls` files must be converted to `.xlsx` or CSV.

## 3. User responsibilities

Users are responsible for ensuring they have the appropriate rights to access,
process, store and share the datasets they supply. Supplying a file to this
Skill does not make it copyright-free, and the Skill does not grant or imply
any license.

- Do not commit real market datasets, vendor exports, broker data or filings
  into a public repository unless their license permits redistribution.
- Public examples and tests in this repository use synthetic data only.
  Real annual reports used elsewhere as local integration fixtures are not
  redistributed through this Skill.
- Keep private or licensed datasets local and out of version control.

## 4. Licensing metadata

The Skill records licensing metadata supplied by the user and never infers
rights from a provider or file name.

Fields (all optional):

| Field | Meaning |
|---|---|
| `source_name` | Human-readable name of the data source or provider |
| `source_url` | Reference URL or document identifier (metadata only; never fetched) |
| `license_name` | License or contract name supplied by the user |
| `usage_scope` | Permitted use stated by the user (for example internal research) |
| `redistribution_allowed` | Boolean or explicit statement supplied by the user |
| `commercial_use_allowed` | Boolean or explicit statement supplied by the user |
| `license_verified` | Whether the user has verified the license terms |

Rules:

- Missing fields are reported as `unknown` (JSON `null`). Unknown licensing
  status stays unknown.
- A provider name alone never implies redistribution or commercial rights.
- Output JSON contains `licensing.metadata` records (scope, ticker, fields,
  status) and a `licensing.notice` stating user responsibility.
- Reports include the licensing table and notice; they do not bundle or
  redistribute raw source rows.
- If licensing metadata is supplied for financial statements or other inputs
  outside snapshots/prices, pass it via `market_data.licensing` with a `scope`
  and optional `ticker`.

Example:

```json
{
  "licensing": [
    {
      "scope": "price_history",
      "ticker": "AAA",
      "source_name": "Local research export",
      "source_url": null,
      "license_name": "Internal research use only",
      "usage_scope": "internal research",
      "redistribution_allowed": false,
      "commercial_use_allowed": null,
      "license_verified": true
    }
  ]
}
```

## 5. Privacy and outputs

- Source file names, formats and hashes are recorded in outputs for
  traceability. Local absolute paths are not written into reports or JSON.
- Raw input rows are not echoed into generated reports; only derived metrics,
  provenance references and metadata are included.
- Benchmark and FX sources are recorded with their supplied source strings and
  dates; they are never retrieved automatically.

## 6. Synthetic samples

The files under `examples/stock-comparison/` are entirely synthetic:

- two fictional companies (`AAA`, a US-listed issuer, and `0700.HK`, a
  Hong Kong-listed issuer with a 4-digit code for format demonstration);
- fictional normalized financial statements, snapshots, price series, a
  synthetic benchmark and a manual HKD-to-USD FX rate.

They contain no real prices, financial statements or vendor data and may be
used, modified and redistributed freely for documentation and tests.
