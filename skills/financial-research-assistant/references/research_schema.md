# Research Schema

All inputs and outputs are JSON-compatible. Plans must not contain NaN,
Infinity, non-string object keys, Python objects, callables or tuples; the
planner rejects non-JSON values before any capability runs.

## Research Plan

Top-level fields allowed for every task: `request_id` (optional string, at
most 200 characters, default `research-001`), `task_type`, `output`,
`licensing`. Other fields are allowed only when listed for the selected task.

| Field | Type | Applies to | Notes |
| --- | --- | --- | --- |
| `task_type` | string | all | One of `financial_calculation`, `company_analysis`, `company_comparison`, `historical_performance`, `comprehensive_research`. |
| `calculation` | string | `financial_calculation` | Registered Financial Calculator name. |
| `inputs` | object | `financial_calculation` | Calculator parameters; required parameters validated by the calculator registry metadata. |
| `rate_unit` | string | `financial_calculation` | `decimal` (default) or `percent`; only explicit percent conversion is allowed. |
| `companies` | array | all except `financial_calculation` | Ticker strings or objects with `ticker` (required), optional `name`, `market` (`US` or `HK`), `financial_report` (path string, normalized payload object or completed analyzer result). Exactly one for `company_analysis`; at least two for other company tasks. |
| `market_data` | object | comparison, historical, comprehensive | Allowed keys: `snapshots`, `prices`, `fx_rates`, `benchmarks`, `risk_free_rate`, `licensing`. |
| `analysis` | object | analysis and comparison tasks | Boolean flags from the task's supported analysis keys. Omitted when `analysis` is supplied means false; omitted `analysis` object applies data-aware defaults. |
| `options` | object | comparison, historical, comprehensive | `use_adjusted_close` (boolean), `annualization_periods` (positive integer). |
| `period` | string | `company_analysis`, comparison, comprehensive | Aligned reporting period id such as `FY2025`; for single-company analysis must exist in the analyzer result. |
| `comparison_currency` | string | comparison, comprehensive | `USD`, `HKD` or `CNY`; requires explicit `fx_rates` when currencies differ. |
| `risk_free_rate` | number | comparison, historical, comprehensive | Annual decimal rate (for example `0.04`); may also be supplied inside `market_data` if not conflicting. |
| `output` | object | all | Allowed keys: `format` (`json` default or `markdown`) and `language` (`en` only). CLI output paths are supplied with `--output` (relative paths use the current working directory; plan input paths resolve against the plan file's directory). |
| `licensing` | object or array | all | Optional licensing metadata records merged with `market_data.licensing`. |

Company identifiers are normalized through Stock Comparison's ticker
normalizer: US symbols such as `AAPL`, `BRK.B` and Hong Kong codes such as
`0700.HK`, `700.HK`, `00700.HK`; a bare numeric code requires an explicit
`market: "HK"`. Ambiguous codes are rejected with `invalid_ticker`. Duplicate
normalized tickers are rejected.

### Market data shapes

- `snapshots`: local `.csv`, `.xlsx` or `.json` path, or inline object/list of
  snapshot records. Each snapshot requires ticker, observation date, price,
  currency, shares outstanding and share class; optional `forward_eps`,
  `forward_eps_period`, `forward_eps_source`, `data_timestamp`, `source`.
- `prices` and `benchmarks`: non-empty mappings of ticker to a local
  `.csv`/`.xlsx`/`.json` path, a list of row objects or a JSON rows object.
  Each price row minimally has date, ticker and close; optional open, high,
  low, adjusted_close, volume, currency, source. Benchmark mapping keys are
  company tickers (benchmark ticker may come from the data or metadata).
- `fx_rates`: list of explicit records with `source_currency`,
  `target_currency`, `rate`, `rate_date`, `source`. The assistant never
  retrieves or infers rates.
- `risk_free_rate`: finite decimal number.
- `licensing`: record(s) with optional `scope`, `ticker` and fields
  `source_name`, `source_url`, `license_name`, `usage_scope`,
  `redistribution_allowed`, `commercial_use_allowed`, `license_verified`.
  Unknown licensing remains unknown; no rights are inferred.

### Path rules and security

- All file paths must be strings, local (URLs with `://` rejected), free of
  control characters, and have allowed extensions: `.pdf`, `.xlsx`, `.csv`,
  `.json` for `financial_report`; `.csv`, `.xlsx`, `.json` for market data.
- Paths are resolved relative to `base_dir` (the CLI uses the plan file's
  directory; the Python API defaults to the current working directory). The
  resolved path must remain inside `base_dir`; traversal (`../`) and symlink
  escapes outside it are rejected with `path_outside_base_dir`.
- Missing files yield `needs_input` with `missing_inputs` naming the field and
  a structured `file_not_found` input issue. Unsupported extensions or
  out-of-base paths fail plan validation (`failed`).
- Plans never name Python callables, modules, expressions or shell commands.
  Only registered capabilities selected by the deterministic task mapping can
  run.

## Research Result

Top-level fields:

| Field | Description |
| --- | --- |
| `schema_version`, `skill` | Schema version and skill name/version. |
| `request_id`, `status`, `task_type` | Identity and execution status (`completed`, `partial`, `failed`, `needs_input`). |
| `companies` | Company overview records (ticker, name, market, accounting standard, reporting currency, fiscal year end, periods, data availability). |
| `execution` | `plan_valid`, ordered `steps` (step_id, capability, skill, status, reason, module statuses), `modules` map, and completed/skipped/failed module lists. |
| `completed_modules`, `skipped_modules`, `failed_modules` | Module names among `financial_calculation`, `financial_analysis`, `valuation_analysis`, `historical_performance`, `risk_analysis`. |
| `missing_inputs`, `errors` | Dotted missing input paths and structured errors. |
| `results` | Per-module structured output: `financial_calculation` (calculator envelope), `financial_analysis` (FSA result or Stock Comparison fundamentals view), `valuation_analysis`, `historical_performance`, `risk_analysis`; absent modules are `null`. |
| `evidence` | Deterministic evidence registry records (`EV001`...). |
| `findings` | Deterministic findings (`F001`...) linked to evidence. |
| `warnings`, `limitations` | Preserved upstream warnings and limitations plus standard assistant limitations; never silently dropped. |
| `missing_data` | Upstream missing-data records (for example FSA missing fields, Stock Comparison skipped/incomplete metrics). |
| `data_sources`, `sources` | Per-module upstream source metadata and aggregated evidence source summary. Per-dataset statuses distinguish `provided`/`ok` (actually supplied), `not_requested`, `unavailable` and `invalid_input`; report text lists only records whose structured status confirms supply. |
| `calculation_assumptions` | Deterministic assumptions and upstream calculator/comparison assumptions. |
| `licensing` | `notice` and `metadata` records normalized as supplied (unknown fields remain `null`). |
| `validation` | `plan_valid`, `plan_errors`, `plan_warnings`, `input_issues`, `upstream` validation summaries and failed checks. |
| `verification` | Deterministic verification report: `valid`, `errors`, `summary` counts. |

## Evidence Record

Required fields: `evidence_id`, `type` (`financial_metric`, `valuation_metric`,
`historical_performance_metric`, `risk_metric`, `calculated_metric`),
`company` (ticker or `null` for calculation/pairwise records), `metric`,
`label`, `value` (finite number when `computed`, otherwise `null`),
`status` (`computed`, `skipped`, `incomplete`, `not_comparable`,
`invalid_input`), `reason` (required for non-computed statuses), `unit`,
`display`, `currency`, `period`, `periods_used`, `formula`, `method`,
`calculator`, `basis`, `convention`, `inputs`, `input_fields`, `assumptions`,
`limitations`, `sources` (detailed provenance list) and `source` (compact
summary with type, input_type, document, file_format, sha256, source_name,
pages, sheets, source_types, observation_date). Optional metadata includes
`category`, `observation_date`, `window`, `price_basis`, `pair`, `currencies`,
`provisional_value` (only for non-computed partial values) and other method
metadata.

- Financial and valuation metric evidence requires a non-empty `period`;
  currency amounts require a currency label.
- Non-computed records never expose a numeric `value`; a partial value (for
  example a debt ratio using incomplete `total_debt`) is stored only as
  `provisional_value` metadata.

## Finding Record

Required fields: `finding_id`, `type` (`metric`, `comparison`, `calculation`,
`pairwise`, `relative_strength`, `risk_observation`, `limitation`,
`hypothesis`), `status` (`supported`, `limited`, `hypothesis`), `statement`,
`companies`, `metric`, `period`, `evidence_ids`, `references`, `limitations`,
`basis`.

- Supported quantitative findings require non-empty `evidence_ids` and
  structured `references`, each with `evidence_id` and numeric `value` that
  matches the evidence record; optional `company`, `metric` and `period` must
  match the evidence when supplied.
- Supported comparative findings (`comparison`, `relative_strength`,
  `risk_observation`) must name at least two companies, reference evidence for
  every named company, and reference a single consistent metric.
- `pairwise` supported findings name exactly two companies and require
  evidence with a matching `pair` field (used for correlation).
- Hypothesis findings must use type `hypothesis` and status `hypothesis`
  together. Incomplete or skipped evidence cannot support a `supported`
  finding; such data gaps are reported as `limitation` findings with status
  `limited`.
- Report generation runs `verify_result()` and raises
  `ReportVerificationError` (structured `details.errors`) if verification
  fails.
