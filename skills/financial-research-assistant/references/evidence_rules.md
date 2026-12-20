# Evidence Rules

The Evidence Registry makes every quantitative research finding traceable to
its value, period, calculation method and source. Evidence is deterministic,
deduplicated and strictly separated from natural language interpretation.

## Evidence records

Each record receives a sequential identifier of the form `EV001`, `EV002`,
... in deterministic execution order. Duplicate registrations with the same
type, company, metric, value, status, period, basis, method, formula, inputs
and source return the existing identifier instead of creating a new record.

Record types:

- `financial_metric`: normalized statement values, ratios and growth from the
  Financial Statement Analyzer or Stock Comparison fundamental metrics.
- `valuation_metric`: market capitalization, EPS, annual-basis trailing P/E,
  forward P/E, earnings yield, P/B, P/S, enterprise value and EV/EBITDA from
  Stock Comparison.
- `historical_performance_metric`: cumulative and annualized price returns.
- `risk_metric`: annualized volatility, maximum drawdown, Sharpe ratio, beta
  and pairwise correlation.
- `calculated_metric`: numeric outputs from a Financial Calculator envelope.

Core fields:

- `evidence_id`, `type`, `metric`, `label`
- `company` (normalized ticker or `null` for calculations and pairwise
  correlation) and `company_name`
- `value` (finite number when `status` is `computed`; otherwise `null`),
  `unit`, `display`, `currency`
- `period` (required for financial and valuation metrics) and `periods_used`
- `status` (`computed`, `skipped`, `incomplete`, `not_comparable`,
  `invalid_input`) and `reason` (mandatory whenever status is not computed)
- `formula`, `method`, `calculator`, `basis`, `convention`
- `inputs`, `input_fields`, `assumptions`, `limitations`
- `sources`: detailed provenance records (statement, field, period, raw
  label/value, page, sheet, mapping method, provenance status, document)
- `source`: compact summary with type, input_type, document, file_format,
  sha256, source_name, pages, sheets, source_types and observation_date
- Optional metadata: `category`, `observation_date`, `window`, `price_basis`,
  `pair`, `currencies`, `observations`, `provisional_value`.

## Status and incompleteness rules

- `computed`: value validated as finite; may support findings if other
  requirements (currency compatibility, aligned periods, comparable basis) are
  met by the upstream Skill.
- `skipped`: not meaningful or missing input; reason names the cause.
- `incomplete`: partial data prevents a safe calculation; for example
  Stock Comparison enterprise value with incomplete debt or single-company
  debt ratios when `total_debt` was derived from only one reported component.
  Partial values are stored only as `provisional_value` metadata and are never
  treated as verified values.
- `not_comparable`: inputs exist but periods, accounting standards/bases,
  currencies or other eligibility checks prevent a valid comparison.
- `invalid_input`: the input series or record failed validation; reason is
  preserved.

Provenance is never fabricated. When a source document, page, sheet, raw value
or license field is unavailable, it is recorded as `null` or empty rather than
invented. Normalized payloads are labelled with input_type `normalized_payload`
and do not expose temporary file names.

## Finding rules

Each finding receives a sequential identifier (`F001`, `F002`, ...) and links
to evidence IDs. Finding types:

- `metric`: single-company computed metric statement.
- `comparison`: side-by-side comparison statement with values and differences.
- `calculation`: Financial Calculator output statement.
- `pairwise`: correlation between two companies.
- `relative_strength`: relative financial advantage for a metric that passes a
  conservative level check (not an absolute strength rating, ranking or
  recommendation). It carries `classification: "relative_financial_advantage"`.
- `risk_observation`: relative financial-risk observation for a metric whose
  weaker value crosses a conservative risk threshold; not an absolute risk
  rating, risk assessment or recommendation. It carries
  `classification: "financial_risk_observation"`.
- Supported `comparison` findings carry `classification: "neutral_observation"`
  and remain the neutral description for negative or ambiguous metrics.
- `limitation`: disclosure that a metric or comparison was not computed, with
  the upstream status and reason; status is `limited`.
- `hypothesis`: explicitly unverified interpretation; requires both type and
  status to be `hypothesis`.

Mandatory rules (all enforced by `verify_result`):

1. Every quantitative finding references at least one existing evidence ID.
2. Supported findings reference only evidence with status `computed`.
3. Supported quantitative findings include structured `references` with
   `evidence_id`, `value` and optional `company`/`metric`/`period`; each
   reference must be listed in `evidence_ids`, match the evidence value within
   numerical tolerance, and match company/metric/period when specified.
4. Comparative findings (`comparison`, `relative_strength`,
   `risk_observation`) with `supported` status name at least two companies,
   reference evidence for every named company, and all referenced evidence
   must share the finding metric.
5. `pairwise` supported findings name exactly two companies and reference
   evidence whose `pair` field matches those companies.
6. Findings never reference nonexistent evidence IDs.
7. Incomplete, skipped, not-comparable or invalid evidence cannot support a
   supported finding; such gaps yield `limitation` findings with status
   `limited`.
8. Hypothesis findings are never counted as supported facts and are rendered
   in a separate unverified hypotheses subsection.
9. Findings never invent financial explanations, company information or
   sources. The deterministic engine generates statements only from evidence
   values and upstream statuses.

## Report verification

`verify_result(result)` returns `{valid, errors, summary}` and checks:

- JSON safety (no NaN/Infinity, string keys, JSON types).
- Evidence integrity, IDs, statuses, reasons, period/currency fields.
- Finding integrity, IDs, types/statuses, hypothesis labels, evidence
  existence, structured value references and comparative coverage.
- Data-quality disclosure: presence of non-computed evidence requires
  warnings or limitations at result level.

Report builders call verification before producing JSON or Markdown and raise
`ReportVerificationError` with the list of errors if verification fails.
Reports also disclose the verification result in Data Quality and Limitations
and show evidence/finding counts.

## Licensing metadata rules

- Optional licensing records may include `scope`, `ticker`, `source_name`,
  `source_url`, `license_name`, `usage_scope`, `redistribution_allowed`,
  `commercial_use_allowed` and `license_verified`.
- Unknown fields remain `null` (rendered as unknown) and are never inferred
  from a provider name or URL; `license_verified` is only what the user supplied.
- The notice states that data is user-supplied, rights are the user's
  responsibility, unknown licensing remains unknown and source datasets are
  not redistributed with generated reports.
- The assistant never uploads, publishes or redistributes user datasets.
