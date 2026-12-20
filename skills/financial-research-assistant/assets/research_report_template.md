# Financial Research Report Template

The deterministic report builder generates Markdown report sections from the
structured Research Result. Sections without supporting data are omitted and
the remaining sections are numbered sequentially. The report distinguishes:

- reported facts and normalized statement values;
- deterministic calculations with recorded methods and conventions;
- factual relative observations (relative strengths and risk observations);
- explicitly labelled unverified hypotheses (if present);
- limitations, missing data and licensing metadata.

The report never contains investment advice, forecasts, price targets or
buy/sell/hold recommendations.

## 1. Executive Summary

- Request ID, task type, status and status explanation.
- Companies and module completion summary.
- Up to five supported findings with finding IDs.
- Missing inputs and structured errors when present.
- Statement that the report contains no investment recommendation.

## 2. Research Scope and Methodology

- Research task and status.
- Module execution status table (completed, skipped, failed).
- Local data supplied (financial statements, snapshots, price history,
  benchmarks, FX rates, calculation inputs).
- Brief deterministic methodology statement.

## 3. Company Overview

- Company identity table: name and ticker, market, accounting standard,
  reporting currency, fiscal year end, reporting periods and data availability.
- Unknown values remain unknown; no company description is generated.

## 4. Financial Performance

- Reported scale and growth: revenue, revenue growth.
- Operating efficiency: asset turnover, receivables turnover, inventory turnover.
- Provenance and calculation method columns.

## 5. Profitability Analysis

- Gross margin, operating margin, net margin, ROA and ROE for the aligned period.
- Comparison differences when available in Comparative Analysis.

## 6. Liquidity and Leverage Comparison

- Liquidity: current ratio, quick ratio, cash ratio.
- Leverage: debt-to-equity, debt-to-assets, interest coverage.
- `equity_multiplier` is computed in single-company Financial Statement
  Analyzer output only; comparison mode does not calculate it.
- Incomplete debt ratios are excluded from computed tables and disclosed as
  incomplete in Data Quality and Limitations.

## 7. Cash Flow Analysis

- Operating cash flow, free cash flow, cash flow margins and conversions,
  capital expenditure ratios.
- Cash flow growth where available.

## 8. Valuation Analysis

- Market capitalization, basic EPS, annual-basis trailing P/E, forward P/E
  (explicit forecast only), earnings yield, P/B, P/S, enterprise value and
  EV/EBITDA.
- Snapshot price and share conventions, reporting currency, period and
  observation date.
- FX conversions require explicit user-supplied rates.

## 9. Historical Market Performance

- Cumulative and annualized local-currency price returns.
- Annualized volatility, maximum drawdown, Sharpe ratio and beta.
- Pairwise correlations on common return observation dates.
- Price basis (close or adjusted close), currency, window and benchmark notes.

## 10. Comparative Analysis

- Evidence-backed comparative findings with finding IDs and evidence IDs.
- Recorded comparison caveats (accounting standards, currency, periods, basis).
- Unverified hypotheses subsection when hypothesis findings exist.

## 11. Relative Financial Advantages

- Only relative financial advantages that pass conservative level checks
  (for example positive profitability, adequate interest coverage or liquidity).
- Negative or ambiguous metrics remain neutral comparisons in Comparative
  Analysis and are not labelled strengths.
- Explicit statement that relative observations are not absolute strength
  ratings, investment recommendations or guarantees and may reflect business
  model, leverage, accounting measurement or scale.

## 12. Relative Financial Risks

- Only factual relative financial-risk observations for metrics that cross a
  conservative risk threshold.
- Negative or ambiguous metrics that do not cross a threshold remain neutral
  comparisons in Comparative Analysis.
- Explicit statement that observations are not absolute risk ratings, a risk
  assessment or an investment recommendation.

## 13. Research Conclusion

- Research status, completed/skipped/failed modules, evidence and finding counts.
- Proportional conclusion limited to validated evidence and disclosed limitations.

## 14. Data Quality and Limitations

- Structured errors and missing inputs.
- Input issues table.
- Metrics not computed (skipped, incomplete, not comparable, invalid input)
  with reasons.
- Upstream validation summaries and failed checks.
- Upstream warnings.
- Limitations and conventions.
- Deterministic verification result.

## 15. Sources and Methodology

- Data sources table: type, input type, document/source name, format, pages or
  sheets, observation dates and evidence types using the source.
- Methodology and calculation assumptions.
- Licensing notice and metadata table; unknown licensing values remain unknown.
