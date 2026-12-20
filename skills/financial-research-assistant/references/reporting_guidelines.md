# Reporting Guidelines

These rules apply both to deterministic report generation in
`report_builder.py` and to the host AI assistant when it explains or
reformats results. The Python package never calls an LLM and never parses
unrestricted natural language to verify numbers; numeric claims are grounded
through the structured evidence/finding contract.

## Separation of facts, calculations and interpretation

Reports and assistant commentary must keep these categories distinct:

- **Reported facts**: values and labels taken from supplied financial
  statements and market data, normalized by the Financial Statement Analyzer
  (for example revenue, total assets, share price, snapshot observation date).
- **Deterministic calculations**: metrics computed by the Financial Calculator,
  Financial Statement Analyzer or Stock Comparison with recorded formulas,
  inputs, conventions and assumptions (for example ROE, current ratio, P/E,
  enterprise value, volatility, Sharpe ratio, WACC).
- **Factual relative observations**: explicit side-by-side comparisons of
  reported or calculated metrics (for example one company's ROE was higher
  than the peer's in the aligned period). These are factual comparisons, not
  rankings or recommendations, and may reflect business model, leverage,
  accounting measurement, scale or period effects. A directional label is used
  only when a conservative level check passes:
  - **Relative financial advantage** (`relative_strength`): the stronger value
    is positive for profitability/growth/turnover, above 1.0 for liquidity or
    interest coverage, or low for leverage. It is not an absolute strength
    rating.
  - **Financial risk observation** (`risk_observation`): the weaker value
    crosses a conservative threshold (for example interest coverage or
    liquidity below 1.0, leverage above 1.0x/0.5x, negative drawdown). It is
    not an absolute risk rating.
  - **Neutral observation** (`comparison`): all other differences, including
    negative profitability or negative interest coverage that do not meet the
    directional gates, remain neutral side-by-side comparisons.
- **Analytical interpretations**: explanations, context or hypotheses offered
  by the host assistant. They must be clearly labelled, proportional to the
  evidence and never presented as calculated facts.
- **Hypotheses**: statements not established by validated evidence must be
  labelled as hypotheses (`type="hypothesis"`, `status="hypothesis"` in the
  finding schema). Unsupported interpretations must never masquerade as
  supported findings.
- **Management statements**: narrative or management commentary from filings
  is not used to adjust financial values; if the host mentions it, label it as
  management commentary and do not attribute calculated numbers to it.

## Mandatory rules for the host LLM

1. Use only validated research results returned by the Skill. Do not invent
   financial values, ratios, prices, shares, periods or forecasts.
2. Do not change calculated numbers, rounding conventions, units, currency
   labels or reporting periods. When quoting a metric, use its evidence value
   and display convention (percentages, multiples or currency amounts).
3. Do not invent citations, page numbers, documents or source links. Cite
   only source documents and evidence IDs present in the result; unknown
   provenance must remain unknown.
4. Do not conceal or soften missing data, skipped metrics, incomplete
   metrics, not-comparable rows, upstream warnings or limitations. Mention
   material data-quality issues when summarizing.
5. Do not present hypotheses as facts. Clearly separate verified findings from
   speculative interpretation.
6. Do not introduce unsupported company claims (business descriptions,
   competitive positions, governance views, forecasts). Use only supplied
   company metadata.
7. Keep conclusions proportional to evidence. A single ratio or multiple is
   not a verdict; explain trade-offs and accounting limitations instead of
   simplifying to "lower P/E is always better".
8. Do not claim real-time market knowledge. All market data is user-supplied
   and may be stale or point-in-time; the package is offline.
9. Do not produce buy, sell or hold recommendations, ratings, price targets
   or forecast ranges. The report is research documentation, not investment advice
   and never a personalized recommendation.
10. Preserve material limitations from the result (`limitations`,
    `warnings`, `missing_inputs`, `missing_data`, `validation`, `licensing`).
11. Keep calculation conventions intact: annual-period trailing P/E and flow
    multiples (no TTM construction, no interim annualization), explicit
    forward EPS only, enterprise value with documented incomplete-debt rules,
    local-currency historical returns without FX translation, explicit FX
    records only, and no accounting standard conversion.
12. When summarizing the report, use the same section order and labels where
    practical, and link findings to their evidence IDs.

## Deterministic Markdown report structure

The report builder emits only sections supported by available data and numbers
the included sections sequentially. Recommended sections from
`assets/research_report_template.md`:

1. Executive Summary (always) - request, status, companies, modules, top
   supported findings, missing inputs/errors, no-advice statement.
2. Research Scope and Methodology (always) - task, module status table, data
   supplied, deterministic methodology statement.
3. Company Overview (when companies exist) - identity/metadata table with
   unknown values shown as unknown; no generated company descriptions.
4. Financial Performance (when revenue/growth/efficiency computed evidence
   exists) - scale, growth and operating efficiency tables.
5. Profitability Analysis (when computed profitability ratios exist).
6. Liquidity and Leverage Analysis/Comparison (when computed liquidity or
   leverage evidence exists; titled "Comparison" when comparative findings
   exist).
7. Cash Flow Analysis (when computed cash flow evidence exists).
8. Valuation Analysis (when computed valuation evidence exists).
9. Historical Market Performance (when computed historical/risk evidence or
   correlations exist).
10. Comparative Analysis (when supported comparison/pairwise findings or
    hypotheses exist) - findings with evidence IDs, comparison caveats and an
    "Unverified hypotheses" subsection when applicable.
11. Relative Financial Advantages (when relative_strength findings exist) -
    factual relative financial advantages that pass conservative positive-level
    or coverage thresholds, with explicit not-absolute-strength and not-advice
    caveats. Negative or ambiguous metrics remain neutral comparisons.
12. Relative Financial Risks (when risk_observation findings exist) - factual
    relative financial-risk observations for metrics that cross a conservative
    risk threshold, with explicit not-a-risk-assessment and not-advice caveats.
13. Research Conclusion (when status is completed/partial and supported
    findings exist) - status, module counts, evidence/finding counts,
    evidence-proportional conclusion, no advice/forecast.
14. Data Quality and Limitations (always) - status, structured errors, missing
    inputs, input issues, metrics not computed with status/reason, upstream
    validation summaries/failed checks, warnings, limitations and
    deterministic verification result.
15. Sources and Methodology (always) - data source table, methodology and
    calculation assumptions, licensing notice and metadata table.

For `financial_calculation` tasks, a `Calculation Results` section is included
with output, value, unit and formula; company sections that do not apply are
omitted.

## Formatting conventions

- Percentages are stored as decimal fractions and shown with two decimals
  (`0.2935` displays as `29.35%`). Differences in percentage metrics are shown
  in percentage points (`pp`).
- Multiples are shown with an `x` suffix and two decimals. Currency amounts
  show the currency code and two decimals; per-share amounts include
  "per share".
- Calculator rate units are displayed in raw decimal and percentage
  equivalence (for example `0.079375 (7.94%)`); counts are shown as integers.
- Tables and statements escape pipe characters and newlines. Missing values
  display as `n/a` or `-`; unknown licensing values display as `unknown`.
- Values in evidence/findings are never silently rounded in the structured
  JSON; only display strings are rounded.

## Example phrasings

Supported fact (calculation finding): "Financial Calculator 'wacc' produced
wacc = 0.079375 (7.94%) from the supplied inputs." (with evidence F/E links in
the report)

Supported comparison finding: "Return on equity (ROE) (FY2025): AAA = 29.35%;
BBB = 39.83%. Difference: BBB vs AAA: +10.48 pp (+35.71% relative to AAA)."
This is a factual comparison and includes recorded caveats; it is not a
recommendation.

Limited finding: "Debt-to-equity for Alpha Test Inc. (AAA) in FY2025 was not
computed (status: incomplete): Total debt for FY2025 is incomplete ... this
ratio uses partial debt data and is not treated as fully verified."

Hypothesis (external): labelled as "Unverified hypothesis: [interpretation]".
It must not be presented in Relative Financial Advantages, Relative
Financial Risks or Research Conclusion as a supported finding.
