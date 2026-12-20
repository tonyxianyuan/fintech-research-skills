# Field Mappings

The mapping registry lives in
`scripts/financial_statement_analyzer/normalization/field_mapping.py`
(`FIELD_SPECS`). Each canonical field declares its statement, value kind, sign
convention, aggregation rule, aliases and exclusion patterns. This document
summarizes the registry; the code is the single source of truth.

Matching rules:

1. Labels are normalized: NFKC, lower case, curly apostrophes and dashes
   unified, "(Note 5)" removed, edge punctuation and bullet dashes stripped,
   whitespace collapsed.
2. A row is matched only against its own statement's field specs, in registry
   order. Exclusions are evaluated before aliases so that similar labels are
   never treated as equivalent.
3. Alias kinds: `exact` (normalized equality), `prefix` (label starts with
   alias at a word boundary, for component lines and long labels such as
   "Accounts receivable, net of allowances ..."), `regex` (EPS combinations).
4. An unlabeled numeric row under a section header is treated as that section's
   subtotal (`"<header> (subtotal)"`, e.g. Tencent's `Revenues (subtotal)`,
   `Current assets (subtotal)`). The matching method records `subtotal_`.
5. Accounting-standard adapters add standard-specific aliases on top of the
   universal registry.

## Income statement

| Canonical field | Representative aliases (EN / zh-Hant / zh-Hans) | Notes |
|---|---|---|
| `revenue` | Revenue; Revenues; Total revenue(s); Net revenue; Total net revenue; Net sales; Sales; Turnover; 收益; 營業收入; 营业收入; 收入 | Excludes cost of revenue, deferred revenue, other revenue, share of profit |
| `cost_of_revenue` | Cost of revenue(s); Cost of sales; Cost of goods sold; 營業成本; 营业成本; 銷貨成本; 销售成本 | Prefix match; components summed; positive expense |
| `gross_profit` | Gross profit; Gross income; 毛利 | Derived as revenue - cost_of_revenue if not reported |
| `research_and_development_expenses` | Research and development (expense); Technology research and development; 研發開支; 研发费用 | Multiple R&D lines summed; some issuers do not present it |
| `selling_and_marketing_expenses` | Selling and marketing expenses; Sales and marketing expense; 銷售及市場推廣開支; 销售及营销开支 | Separate line when presented |
| `general_and_administrative_expenses` | General and administrative expenses; Administrative expenses; 一般及行政開支; 管理费用 | Separate line when presented |
| `selling_general_and_administrative_expenses` | Selling, general and administrative (expenses); SG&A | Combined line |
| `other_operating_expenses` | Other operating expense(s); 其他經營費用; 其他经营费用 | Separately presented other operating lines; positive expense magnitude; multiple lines summed |
| `operating_expenses` | Total operating expenses; Operating expenses; 經營費用; 营业费用 | Not mapped from "Total cost and operating expenses" (which includes cost of revenue); directly reported totals are preferred; otherwise derived from >= 2 operating expense components (including other operating expenses) when absent |
| `operating_income` | Operating income; Operating profit; Loss from operations; Income (loss) from operations; 經營溢利; 营业利润 | EBIT proxy for ratios |
| `interest_expense` | Interest expense; Finance costs; Finance cost; 財務費用; 财务费用; 利息支出 | Positive magnitude; finance costs may include non-interest items |
| `interest_income` | Interest income; Finance income; 利息收入 | Signed |
| `income_before_tax` | Income before income taxes; Loss before (benefit from) provision for income taxes; Profit before income tax; Profit before taxation; 除稅前溢利; 利润总额 | Signed |
| `income_tax_expense` | Income tax expense(s); (Benefit from) provision for income taxes; Benefit from (provision for) income taxes; Taxation; 所得稅開支; 所得税费用 | Standardized positive = tax expense, negative = tax benefit; parenthesized IFRS/HKFRS expenses become positive; "Benefit from ..." lines are negative; reported sign preserved in provenance |
| `net_income` | Net Income; Net income; Net loss; Profit for the year; Profit for the period; Loss for the year; 年內溢利; 淨利潤; 净利润 | Excludes attributable-to, NCI, per share, comprehensive |
| `profit_attributable_to_owners` | Profit Attributable to Owners; Profit attributable to equity holders of the Company; Profit attributable to owners of the Company; Equity holders of the Company; Owners of the Company; 歸屬於本公司權益持有人; 归属于母公司所有者的净利润 | Distinct from `net_income` |
| `basic_eps` | Basic EPS; Basic; Net loss per share, basic and diluted; 基本每股盈利; 基本每股收益 | Per share, not unit-scaled; combined "basic and diluted" lines populate both EPS fields |
| `diluted_eps` | Diluted EPS; Diluted; 每股攤薄盈利; 稀释每股收益 | Per share, not unit-scaled |

## Balance sheet

| Canonical field | Representative aliases | Notes |
|---|---|---|
| `cash_and_cash_equivalents` | Cash and cash equivalents; Cash and bank balances; 貨幣資金; 货币资金; 現金及現金等價物; 现金及现金等价物 | Excludes restricted cash |
| `restricted_cash` | Restricted cash; 受限制現金 | Optional |
| `short_term_investments` | Short-term investments; Short-term marketable debt securities; Marketable securities; Marketable equity securities; 交易性金融資產 | Prefix match; multiple lines summed |
| `accounts_receivable` | Accounts receivable (net); Trade receivables; Trade and notes receivables; Trade and other receivables; 應收賬款; 应收账款 | Prefix match handles "net of allowances ..." |
| `inventory` | Inventory; Inventories; Inventory, net; 存貨; 存货 | Excludes inventory turnover/provision |
| `current_assets` | Total current assets; 流動資產合計; 流动资产合计 | Also section subtotal rows |
| `non_current_assets` | Total non-current assets; 非流動資產合計; 非流动资产合计 | Optional; not every issuer presents it |
| `total_assets` | Total assets; 資產總值; 資產總額; 资产总额; 资产总计; 總資產; 总资产 | |
| `accounts_payable` | Accounts payable; Trade payables; Trade and other payables; 應付賬款; 应付账款 | Excludes accrued liabilities and notes payable |
| `short_term_debt` | Short-term borrowings; Current portion of long-term debt; Borrowings (current section); Notes payable (current section); 短期借款; 應付票據 | Section-restricted to `current_liabilities`; components summed |
| `long_term_debt` | Long-term debt, net; Long-term borrowings; Borrowings (non-current section); Notes payable (non-current section); Convertible senior notes, net; Convertible promissory note; Revolving credit facility; 長期借款; 應付債券 | Section-restricted to `noncurrent_liabilities`; explicit long-term labels also map without a section header; components summed |
| `total_debt` | (derived) | Sum of reported `short_term_debt + long_term_debt` components; lease liabilities excluded; if a component is not reported the total is marked `incomplete` with a warning (missing component excluded, not measured as zero) |
| `current_liabilities` | Total current liabilities; 流動負債合計; 流动负债合计 | Also section subtotal rows |
| `non_current_liabilities` | Total non-current liabilities; 非流動負債合計; 非流动负债合计 | Optional |
| `total_liabilities` | Total liabilities; 負債合計; 负债合计 | Excludes the "total liabilities and equity" footing line |
| `equity_attributable_to_owners` | Equity attributable to equity holders of the Company; Equity attributable to owners of the Company; 歸屬於母公司所有者權益 | Optional |
| `non_controlling_interests` | Non-controlling interests; Noncontrolling interests; Minority interests; 少數股東權益 | Optional |
| `total_equity` | Total equity; Total stockholders' equity; Total shareholders' equity; Total Stockholders' Deficit; 權益總額; 所有者權益合計; 股东权益合计 | May be negative |
| `total_liabilities_and_equity` | Total liabilities and stockholders' equity; Total equity and liabilities; Total Liabilities, Convertible redeemable preferred stock, and Stockholders' equity; 負債及權益總計 | Footing line |

## Cash flow statement

| Canonical field | Representative aliases | Notes |
|---|---|---|
| `operating_cash_flow` | Net cash provided by (used in) operating activities; Net cash generated from operating activities; Net cash flows used in operating activities; Net cash generated from/(used in) operating activities; 經營活動產生的現金流量淨額; 经营活动产生的现金流量净额; 經營活動所得現金淨額 | Signed |
| `investing_cash_flow` | Net cash used in investing activities; Net cash (used in) provided by investing activities; Net cash flows used in investing activities; 投資活動產生的現金流量淨額; 投资活动产生的现金流量净额 | Signed |
| `financing_cash_flow` | Net cash provided by (used in) financing activities; Net cash generated from/(used in) financing activities; Net cash flows used in financing activities; 籌資活動產生的現金流量淨額; 筹资活动产生的现金流量净额 | Signed |
| `capital_expenditure` | Purchases of property and equipment; Purchase of property, plant and equipment[, land use rights and intangible assets]; Purchase of/prepayments for property, plant and equipment...; 購建固定資產...; 购建固定资产... | Positive magnitude; prefix match; excludes proceeds, accrued-but-not-paid and supplemental lines |
| `depreciation_and_amortization` | Depreciation and amortization; Depreciation and amortisation; 折舊及攤銷; 折旧及摊销 | Often only in notes (unavailable) |
| `dividends_paid` | Dividends paid; Dividends paid to the Company's shareholders; 分配股利、利润或偿付利息支付的现金 | Positive magnitude; excludes non-controlling interests |
| `share_repurchases` | Purchase/repurchase of treasury stock; Payments for repurchase of shares; Payments for shares repurchase; 回購股份; 回购股份 | Positive magnitude; excludes share-award scheme purchases and tax withholding |
| `net_change_in_cash` | Net increase (decrease) in cash and cash equivalents; Net (decrease) increase in cash, cash equivalents and restricted cash; Net decrease in cash and cash equivalents; 現金及現金等價物淨增加額 | Signed; FX convention validated separately |
| `effect_of_exchange_rate_on_cash` | Net effect of foreign exchange rate changes on cash...; Effect of foreign exchange rates on cash; Exchange (losses)/gains on cash and cash equivalents; 匯率變動對現金及現金等價物的影響 | Signed |
| `cash_beginning_of_period` | Cash, cash equivalents and restricted cash - beginning of period; Cash and cash equivalents at beginning of the year; 現金及現金等價物期初餘額 | Used for roll-forward check |
| `cash_end_of_period` | Cash, cash equivalents and restricted cash - end of period; Cash and cash equivalents at end of the year; 現金及現金等價物期末餘額 | Used for roll-forward check |

## Not mapped on purpose

- Value-added service / segment revenue breakdowns, cost breakdowns other than
  total cost of revenue, other gains/losses, share of profit of associates,
  non-controlling interest share of profit, weighted-average share counts,
  "Total cost and operating expenses" (includes cost of revenue).
- Statement-of-comprehensive-income and statement-of-changes-in-equity lines.
- Note disclosures (leases, taxes, segments) are not used to adjust values.

Duplicate rows with the same normalized label inside an aggregated field are
treated as repeated extraction artifacts: the first occurrence is kept and a
warning identifies both source locations; distinct component labels are still
summed. Statement scope (`consolidated`, `parent_company`, `unspecified`) is
detected from titles/table labels; consolidated candidates are preferred when
multiple statements of one type exist, and ambiguous/unqualified selections
produce a warning.

## Adding a mapping

1. Add or extend the `FieldSpec` in `field_mapping.py` (aliases, prefixes,
   regex, exclusions, sign, aggregation, sections).
2. Add a golden-dataset expectation in `tests/golden/` and a test in
   `tests/fsa/`.
3. Update this reference document.
