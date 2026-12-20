# Stock Comparison Report Template

The Markdown report is generated from the structured JSON result. Sections are
included only when supported by available data. The report distinguishes
reported facts, deterministic calculations and analytical interpretation
prompts, and never contains investment advice.

## 1. Executive Summary

- Comparison mode and analyses run.
- Companies, reporting period alignment, snapshot availability.
- Metric status counts per comparison category.
- Number of material differences identified and data-quality issue counts.
- Statement that the report is not investment advice.

## 2. Company Overview

- Company identity table: ticker, name, market, share class, accounting
  standard, reporting currency, periods, data availability.
- Market snapshot details: observation date, price, currency, shares
  outstanding, share class, source, data timestamp.
- Financial statement input sources.

## 3. Financial Performance Comparison

- Reporting period alignment statement.
- Scale and growth: revenue, revenue growth.
- Operating efficiency: asset turnover, receivables turnover, inventory
  turnover.
- Notes for non-computed rows and caveats.

## 4. Profitability Comparison

- Gross margin, operating margin, net margin, ROA, ROE.
- Differences versus the base company; notes and caveats.

## 5. Liquidity and Leverage Comparison

- Current ratio, quick ratio, cash ratio.
- Debt-to-equity, debt-to-assets, interest coverage.
- Notes and caveats.

## 6. Cash Flow Comparison

- Operating cash flow, free cash flow, operating cash flow growth, cash
  conversion.
- Currency conversion notes when comparison currency is used.

## 7. Valuation Comparison

- Market capitalization, EPS, trailing P/E (annual-basis), forward P/E, earnings yield, P/B,
  P/S, enterprise value, EV/EBITDA.
- FX conversions used for valuation.

## 8. Historical Stock Performance

- Per-company price basis, currency and observation window.
- Cumulative return, annualized return.
- Relative performance over common dates.
- Notes and currency caveats.

## 9. Risk Comparison

- Annualized volatility, maximum drawdown, Sharpe ratio, beta.
- Pairwise return correlation table with window and observation counts.
- Notes for skipped correlations and beta.

## 10. Key Differences

- Numbered material differences.
- Each item: factual observation, neutral interpretation prompt (not advice),
  caveats.
- Statement of deterministic materiality screens.

## 11. Data Quality and Limitations

- Validation summary and structured issues.
- Warnings (including upstream Financial Statement Analyzer warnings).
- Missing data records.
- Limitations.
- Calculation assumptions and conventions.

## 12. Sources and Methodology

- Data sources by category (financial statements, snapshots, prices,
  benchmarks, FX rates).
- Methodology summary (Financial Statement Analyzer and Financial Calculator
  integration, deterministic offline pipeline).
- Licensing metadata table with unknown values marked unknown.
- Licensing notice and user responsibility statement.
