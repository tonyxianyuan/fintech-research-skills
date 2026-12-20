"""Canonical financial field registry and context-aware label mapping.

Every supported financial statement field is declared once with its statement
type, value kind (flow/stock/per-share), sign convention, aggregation rule and
label aliases (English, Traditional Chinese and Simplified Chinese). Aliases
are matched against normalized labels only; they are never inferred from
unrelated rows. Fields restricted to a balance sheet section can declare
``sections`` (for example current vs non-current debt) so that identical labels
such as "Borrowings" are mapped by context.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field as dc_field
from functools import lru_cache
from typing import Any, Iterable

from ..models import STATEMENT_TYPES


@dataclass(frozen=True)
class FieldSpec:
    name: str
    statement: str
    label: str
    description: str
    kind: str = "flow"  # flow | stock | per_share
    unit: str = "money"  # money | per_share
    sign: str = "as_reported"  # as_reported | expense_positive | tax_expense
    aggregation: str = "single"  # single | sum
    aliases: tuple[str, ...] = ()
    prefix_aliases: tuple[str, ...] = ()
    regex_aliases: tuple[str, ...] = ()
    exclude: tuple[str, ...] = ()
    sections: tuple[str, ...] | None = None
    section_optional_aliases: tuple[str, ...] = ()
    dc_field_meta: dict[str, Any] = dc_field(default_factory=dict, compare=False, repr=False)


@dataclass
class MatchResult:
    field: str | None = None
    method: str | None = None
    context_warning: str | None = None


# ---------------------------------------------------------------------------
# Label normalization
# ---------------------------------------------------------------------------

_DASH_TRANSLATION = str.maketrans({
    "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
    "\u2013": "-", "\u2014": "-", "\u2212": "-", "\u00a0": " ",
})


def normalize_label(label: str) -> str:
    """Normalize a statement row label for alias matching.

    Keeps wording intact (including "(loss)", "(deficit)" and qualifiers) while
    unifying case, apostrophes, dashes, whitespace and edge punctuation.
    """
    text = unicodedata.normalize("NFKC", str(label)).translate(_DASH_TRANSLATION).lower()
    text = re.sub(r"\(notes?\s+[^)]*\)", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = text.strip(" :;.")
    text = re.sub(r"^[-•*]+\s*", "", text).strip()
    return text


# ---------------------------------------------------------------------------
# Field definitions
# ---------------------------------------------------------------------------

_INCOME_SPECS: tuple[FieldSpec, ...] = (
    FieldSpec(
        "gross_profit", "income_statement", "Gross Profit",
        "Revenue less cost of revenue.",
        aliases=("gross profit", "gross profit (loss)", "gross income", "毛利", "毛利潤", "毛利润"),
        exclude=("margin", "growth"),
    ),
    FieldSpec(
        "cost_of_revenue", "income_statement", "Cost of Revenue",
        "Direct cost of revenue / cost of sales. Normalized as a positive expense magnitude; components are summed when several cost lines are reported.",
        sign="expense_positive", aggregation="sum",
        aliases=("cost of revenue", "cost of revenues", "cost of sales", "cost of goods sold", "cost of goods and services sold", "cost of products sold", "cost of services", "營業成本", "营业成本", "銷貨成本", "销售成本", "收入成本"),
        prefix_aliases=("cost of revenue", "cost of revenues", "cost of sales", "cost of goods sold", "cost of goods and services sold", "營業成本", "营业成本", "銷貨成本", "销售成本"),
        exclude=("total cost and operating", "total costs and operating", "operating expenses", "selling", "administrative", "research", "distribution"),
    ),
    FieldSpec(
        "research_and_development_expenses", "income_statement", "Research and Development Expenses",
        "Research and development expense lines. Normalized as positive expense magnitude; multiple reported R&D lines are summed.",
        sign="expense_positive", aggregation="sum",
        aliases=("research and development expenses", "research and development expense", "research and development", "research & development", "technology research and development", "研究及開發開支", "研发费用", "研發費用", "研发开支", "研發開支", "研发支出", "研發支出"),
        prefix_aliases=("research and development", "research & development", "technology research and development", "研发费用", "研發費用", "研发开支", "研發開支"),
        exclude=("capitalized", "acquired", "in-process", "amortization", "impairment"),
    ),
    FieldSpec(
        "selling_and_marketing_expenses", "income_statement", "Selling and Marketing Expenses",
        "Selling and marketing expense line when presented separately.",
        sign="expense_positive",
        aliases=("selling and marketing expenses", "selling and marketing expense", "sales and marketing expenses", "sales and marketing expense", "selling expenses", "selling expense", "sales expenses", "銷售及市場推廣開支", "销售及营销开支", "銷售費用", "销售费用"),
        prefix_aliases=("selling and marketing", "sales and marketing", "銷售及市場推廣", "销售及营销", "銷售費用", "销售费用"),
        exclude=("general and administrative",),
    ),
    FieldSpec(
        "general_and_administrative_expenses", "income_statement", "General and Administrative Expenses",
        "General and administrative (or administrative) expense line when presented separately.",
        sign="expense_positive",
        aliases=("general and administrative expenses", "general and administrative expense", "administrative expenses", "administrative expense", "g&a expenses", "g&a", "一般及行政開支", "管理费用", "管理費用"),
        prefix_aliases=("general and administrative", "administrative expenses", "administrative expense", "一般及行政", "管理费用", "管理費用"),
        exclude=("selling, general", "selling general", "total", "other", "depreciation"),
    ),
    FieldSpec(
        "selling_general_and_administrative_expenses", "income_statement", "Selling, General and Administrative Expenses",
        "Combined selling, general and administrative expense line.",
        sign="expense_positive",
        aliases=("selling, general and administrative expenses", "selling, general and administrative expense", "selling, general and administrative", "selling general and administrative", "sg&a expenses", "sg&a", "銷售、一般及行政開支", "销售、一般及行政开支"),
        prefix_aliases=("selling, general and administrative", "selling general and administrative", "銷售、一般及行政", "销售、一般及行政"),
    ),
    FieldSpec(
        "other_operating_expenses", "income_statement", "Other Operating Expenses",
        "Separately presented other operating expense lines (for example other operating expense). Normalized as positive expense magnitudes; multiple lines are summed.",
        sign="expense_positive", aggregation="sum",
        aliases=("other operating expenses", "other operating expense", "其他經營費用", "其他经营费用", "其他營業費用", "其他营业费用"),
        prefix_aliases=("other operating expense", "other operating expenses"),
        exclude=("income", "total", "cost of", "non-operating", "nonoperating"),
    ),
    FieldSpec(
        "operating_expenses", "income_statement", "Operating Expenses",
        "Total operating expenses as reported. When absent, a derived value may be computed from separately reported operating expense lines.",
        sign="expense_positive",
        aliases=("operating expenses", "total operating expenses", "operating costs and expenses", "total operating costs and expenses", "經營費用", "经营费用", "營業費用", "营业费用"),
        exclude=("cost of revenue", "cost of sales", "cost and operating"),
    ),
    FieldSpec(
        "operating_income", "income_statement", "Operating Income",
        "Operating income / operating profit (loss) as reported. Used as the EBIT proxy for ratio calculations.",
        aliases=("operating income", "operating income (loss)", "operating (loss) income", "operating profit", "operating profit (loss)", "operating profit/(loss)", "operating profit/(loss) for the year", "income from operations", "income (loss) from operations", "(loss) income from operations", "loss from operations", "profit from operations", "profit (loss) from operations", "經營溢利", "营业利润", "營業利潤", "經營利潤", "经营利润"),
        exclude=("margin", "growth", "cash flow"),
    ),
    FieldSpec(
        "interest_expense", "income_statement", "Interest Expense",
        "Interest expense or finance costs. Normalized as positive expense magnitude. In HKFRS/IFRS filings finance costs may include items beyond interest.",
        sign="expense_positive",
        aliases=("interest expense", "interest expenses", "interest expense, net", "finance costs", "finance cost", "finance costs, net", "interest on borrowings", "財務費用", "财务费用", "利息支出", "利息費用", "利息费用"),
        exclude=("income", "capitalized", "coverage", "paid"),
    ),
    FieldSpec(
        "interest_income", "income_statement", "Interest Income",
        "Interest income / finance income as reported (signed).",
        aliases=("interest income", "interest revenue", "finance income", "interest income, net", "利息收入"),
        exclude=("expense", "paid", "received"),
    ),
    FieldSpec(
        "income_before_tax", "income_statement", "Income Before Tax",
        "Income (loss) before income taxes as reported (signed).",
        aliases=(
            "income before income taxes", "income (loss) before income taxes", "loss before (benefit from) provision for income taxes",
            "loss before benefit from (provision for) income taxes", "income before tax", "income before taxes", "income (loss) before tax",
            "loss before income taxes", "loss before tax", "profit before income tax", "profit before taxation", "profit before tax",
            "profit (loss) before tax", "profit (loss) before income tax", "profit before income tax expense", "除稅前溢利", "除税前利润",
            "除税前溢利", "利润总额", "利潤總額", "税前利润",
        ),
        exclude=("margin", "effective", "rate"),
    ),
    FieldSpec(
        "income_tax_expense", "income_statement", "Income Tax Expense",
        "Income tax expense (positive = expense, negative = benefit). Parenthesized IFRS/HKFRS tax expenses are normalized to positive expense; lines labelled 'Benefit from ...' are signed so benefits are negative.",
        sign="tax_expense",
        aliases=(
            "income tax expense", "income tax expenses", "income tax (expense) benefit", "income tax benefit (expense)",
            "(benefit from) provision for income taxes", "benefit from (provision for) income taxes", "provision for income taxes",
            "income tax provision", "income tax benefit", "benefit from income taxes", "taxation", "income taxes", "所得稅開支",
            "所得税费用", "所得稅費用", "所得税",
        ),
        exclude=("deferred", "current", "payable", "rate", "effective", "margin"),
    ),
    FieldSpec(
        "net_income", "income_statement", "Net Income",
        "Net income (loss) / profit (loss) for the year attributable to the Group including non-controlling interests (signed).",
        aliases=(
            "net income", "net loss", "net income (loss)", "net loss (income)", "net (loss) income", "net (income) loss", "net profit",
            "net profit (loss)", "profit for the year", "profit for the period", "loss for the year", "loss for the period",
            "profit (loss) for the year", "profit/(loss) for the year", "年內溢利", "年内利润", "年度利潤", "年度利润", "淨利潤", "净利润",
            "淨溢利", "净溢利",
        ),
        exclude=("attributable", "non-controlling", "noncontrolling", "minority", "per share", "comprehensive", "margin", "before", "interest", "other"),
    ),
    FieldSpec(
        "profit_attributable_to_owners", "income_statement", "Profit Attributable to Owners",
        "Profit attributable to equity holders / owners of the Company when separately reported.",
        aliases=(
            "net income attributable to the company", "net loss attributable to the company", "net income attributable to common stockholders",
            "net loss attributable to common stockholders", "net income attributable to common shareholders",
            "net loss attributable to common shareholders", "net income attributable to owners of the company",
            "net loss attributable to owners of the company", "profit attributable to equity holders of the company",
            "profit attributable to owners of the company", "profit attributable to equity holders", "profit attributable to owners",
            "profit attributable to shareholders", "profit attributable to owners of the parent", "profit attributable to the parent",
            "equity holders of the company", "owners of the company", "歸屬於本公司權益持有人", "归属于母公司股东的净利润",
            "归属于母公司所有者的净利润", "歸屬於母公司股東的淨利潤", "歸屬於母公司所有者",
        ),
        exclude=("per share", "dividend"),
    ),
    FieldSpec(
        "basic_eps", "income_statement", "Basic EPS",
        "Basic earnings per share (signed).",
        kind="flow", unit="per_share",
        aliases=("basic eps", "basic earnings per share", "basic", "每股基本盈利", "基本每股收益", "基本每股收益(元/股)"),
        regex_aliases=(r".*\bper share\b.*\bbasic\b.*",),
        exclude=("weighted", "shares used", "dividend"),
    ),
    FieldSpec(
        "diluted_eps", "income_statement", "Diluted EPS",
        "Diluted earnings per share (signed).",
        kind="flow", unit="per_share",
        aliases=("diluted eps", "diluted earnings per share", "diluted", "每股攤薄盈利", "稀释每股收益"),
        regex_aliases=(r".*\bper share\b.*\bdiluted\b.*",),
        exclude=("weighted", "shares used", "dividend"),
    ),
    FieldSpec(
        "revenue", "income_statement", "Revenue",
        "Total revenue / net revenue / net sales / turnover (positive).",
        aliases=(
            "revenue", "revenues", "total revenue", "total revenues", "net revenue", "net revenues", "total net revenue",
            "total net revenues", "net sales", "sales", "turnover", "total turnover", "operating revenue", "operating revenues",
            "revenue from operations", "收益", "營業收入", "营业收入", "營業總收入", "营业总收入", "收入", "銷售收入", "销售收入",
        ),
        exclude=("cost of", "costs of", "deferred", "unearned", "other", "share of", "per share", "margin", "growth"),
    ),
)

_BALANCE_SPECS: tuple[FieldSpec, ...] = (
    FieldSpec(
        "total_liabilities_and_equity", "balance_sheet", "Total Liabilities and Equity",
        "Reported balance sheet footing line (total liabilities and equity).",
        kind="stock",
        aliases=(
            "total liabilities and stockholders' equity", "total liabilities and stockholders' deficit",
            "total liabilities and shareholders' equity", "total liabilities and shareholders' deficit",
            "total liabilities and equity", "total equity and liabilities",
            "total liabilities, convertible redeemable preferred stock, and stockholders' equity",
            "total liabilities, redeemable preferred stock, and stockholders' equity",
            "total liabilities, mezzanine equity and stockholders' equity", "負債及權益總計", "负债和所有者权益总计", "负债及股东权益总计",
        ),
    ),
    FieldSpec(
        "total_assets", "balance_sheet", "Total Assets",
        "Total assets (point in time).",
        kind="stock",
        aliases=("total assets", "assets, total", "資產總值", "資產總額", "资产总额", "资产总计", "總資產", "总资产"),
        exclude=("current", "non-current", "noncurrent", "per share"),
    ),
    FieldSpec(
        "total_liabilities", "balance_sheet", "Total Liabilities",
        "Total liabilities (point in time).",
        kind="stock",
        aliases=("total liabilities", "liabilities, total", "總負債", "负债合计", "負債合計"),
        exclude=("current", "non-current", "noncurrent", "and equity", "and stockholders", "and shareholders", "and owners"),
    ),
    FieldSpec(
        "total_equity", "balance_sheet", "Total Equity",
        "Total equity (shareholders' / stockholders' equity or deficit) including non-controlling interests. May be negative.",
        kind="stock",
        aliases=(
            "total equity", "total shareholders' equity", "total stockholders' equity", "total shareholders' deficit",
            "total stockholders' deficit", "total shareholders' equity (deficit)", "total stockholders' equity (deficit)",
            "total shareholders' equity/(deficit)", "total equity (deficit)", "權益總額", "权益总额", "所有者權益合計",
            "所有者权益合计", "股東權益合計", "股东权益合计",
        ),
        exclude=("and liabilities", "liabilities and", "non-controlling", "noncontrolling", "minority", "attributable to owners", "attributable to equity holders"),
    ),
    FieldSpec(
        "equity_attributable_to_owners", "balance_sheet", "Equity Attributable to Owners",
        "Equity attributable to owners / equity holders of the Company (excluding non-controlling interests).",
        kind="stock",
        aliases=(
            "equity attributable to owners of the company", "equity attributable to owners of the parent",
            "equity attributable to equity holders of the company", "equity attributable to shareholders of the company",
            "total equity attributable to owners of the company", "total equity attributable to owners of the parent",
            "歸屬於母公司所有者權益", "归属于母公司所有者权益", "归属于母公司股东权益",
        ),
        exclude=("non-controlling",),
    ),
    FieldSpec(
        "non_controlling_interests", "balance_sheet", "Non-controlling Interests",
        "Non-controlling (minority) interests within total equity.",
        kind="stock",
        aliases=("non-controlling interests", "noncontrolling interests", "non controlling interests", "minority interests", "非控制性權益", "少數股東權益", "少数股东权益"),
        exclude=("profit", "loss", "share of"),
    ),
    FieldSpec(
        "current_assets", "balance_sheet", "Current Assets",
        "Total current assets (reported total or section subtotal).",
        kind="stock",
        aliases=("total current assets", "current assets, total", "current assets (subtotal)", "current assets", "流動資產合計", "流动资产合计", "流動資產總額", "流动资产总额"),
        exclude=("non-current", "noncurrent", "other", "per share", "total non"),
    ),
    FieldSpec(
        "non_current_assets", "balance_sheet", "Non-current Assets",
        "Total non-current assets (reported total or section subtotal).",
        kind="stock",
        aliases=("total non-current assets", "total noncurrent assets", "non-current assets, total", "non-current assets (subtotal)", "noncurrent assets (subtotal)", "non-current assets", "noncurrent assets", "非流動資產合計", "非流动资产合计"),
        exclude=("per share", "total current assets"),
    ),
    FieldSpec(
        "current_liabilities", "balance_sheet", "Current Liabilities",
        "Total current liabilities (reported total or section subtotal).",
        kind="stock",
        aliases=("total current liabilities", "current liabilities, total", "current liabilities (subtotal)", "current liabilities", "流動負債合計", "流动负债合计", "流動負債總額", "流动负债总额"),
        exclude=("non-current", "noncurrent", "other", "per share", "total non"),
    ),
    FieldSpec(
        "non_current_liabilities", "balance_sheet", "Non-current Liabilities",
        "Total non-current liabilities (reported total or section subtotal).",
        kind="stock",
        aliases=("total non-current liabilities", "total noncurrent liabilities", "non-current liabilities, total", "non-current liabilities (subtotal)", "noncurrent liabilities (subtotal)", "non-current liabilities", "noncurrent liabilities", "非流動負債合計", "非流动负债合计"),
        exclude=("per share", "total current liabilities"),
    ),
    FieldSpec(
        "cash_and_cash_equivalents", "balance_sheet", "Cash and Cash Equivalents",
        "Cash and cash equivalents (point in time).",
        kind="stock",
        aliases=("cash and cash equivalents", "cash and cash equivalent", "cash and bank balances", "cash at bank and on hand", "貨幣資金", "货币资金", "現金及現金等價物", "现金及现金等价物", "現金及銀行結餘", "现金及银行结余"),
        exclude=("restricted", "beginning", "end of", "total cash", "included in", "reconciliation", "per share", "paid"),
    ),
    FieldSpec(
        "restricted_cash", "balance_sheet", "Restricted Cash",
        "Restricted cash presented separately within assets.",
        kind="stock",
        aliases=("restricted cash", "restricted cash and cash equivalents", "受限制現金", "受限资金"),
    ),
    FieldSpec(
        "short_term_investments", "balance_sheet", "Short-term Investments",
        "Short-term / marketable investments held as current assets. Multiple reported categories are summed.",
        kind="stock", aggregation="sum",
        aliases=("short-term investments", "short term investments", "short-term marketable securities", "short-term marketable debt securities", "marketable securities", "marketable equity securities", "交易性金融資產", "交易性金融资产"),
        prefix_aliases=("short-term investments", "short term investments", "short-term marketable", "marketable securities", "marketable equity securities", "交易性金融資產", "交易性金融资产"),
        exclude=("long-term", "non-current", "noncurrent", "proceeds", "purchase", "maturity", "disposal"),
    ),
    FieldSpec(
        "accounts_receivable", "balance_sheet", "Accounts Receivable",
        "Trade / accounts receivable, net of allowances where presented.",
        kind="stock",
        aliases=("accounts receivable", "accounts receivable, net", "trade receivables", "trade and notes receivables", "trade and other receivables", "trade and bills receivables", "receivables, net", "notes receivable", "應收賬款", "应收账款", "應收票據", "应收票据", "應收貿易賬款", "应收贸易账款"),
        prefix_aliases=("accounts receivable", "trade receivables", "trade and notes receivable", "trade and other receivable", "trade and bills receivable", "應收賬款", "应收账款", "應收貿易賬款", "应收贸易账款"),
        exclude=("related party", "turnover", "written off", "allowance for", "expected credit", "other receivable"),
    ),
    FieldSpec(
        "inventory", "balance_sheet", "Inventory",
        "Inventory / inventories (point in time).",
        kind="stock",
        aliases=("inventory", "inventories", "inventory, net", "inventories, net", "存貨", "存货", "存貨淨額", "存货净额"),
        exclude=("turnover", "provision", "write", "obsolete", "impairment", "changes in", "purchase"),
    ),
    FieldSpec(
        "accounts_payable", "balance_sheet", "Accounts Payable",
        "Accounts payable / trade payables (point in time).",
        kind="stock",
        aliases=("accounts payable", "trade payables", "trade and other payables", "應付賬款", "应付账款", "應付貿易賬款", "应付贸易账款", "應付賬款及票據", "应付账款及票据"),
        prefix_aliases=("accounts payable", "trade payables", "trade and other payable", "應付賬款", "应付账款", "應付貿易賬款", "应付贸易账款"),
        exclude=("accrued", "and accrued", "turnover", "included in", "decrease", "increase", "other payables", "notes payable"),
    ),
    FieldSpec(
        "short_term_debt", "balance_sheet", "Short-term Debt",
        "Interest-bearing debt classified as current: short-term borrowings, current portion of long-term debt, current notes payable. Multiple lines are summed. Lease liabilities are excluded.",
        kind="stock", aggregation="sum",
        aliases=("short-term borrowings", "short-term debt", "short term debt", "short-term loans", "current portion of long-term debt", "current portion of long-term borrowings", "current borrowings", "borrowings", "notes payable", "current notes payable", "commercial paper", "短期借款", "短期負債", "短期负债", "一年內到期的長期借款", "一年内到期的非流动负债", "應付票據", "应付票据"),
        exclude=("long-term", "non-current", "noncurrent", "lease", "repayment", "proceeds", "payments", "interest payable"),
        sections=("current_liabilities",),
    ),
    FieldSpec(
        "long_term_debt", "balance_sheet", "Long-term Debt",
        "Interest-bearing debt classified as non-current: borrowings, notes payable, convertible notes, term debt and revolving facilities classified as non-current. Multiple lines are summed. Lease liabilities and other payables are excluded.",
        kind="stock", aggregation="sum",
        aliases=("long-term borrowings", "long-term debt", "long-term debt, net", "long term debt", "bonds payable", "senior notes", "senior notes, net", "notes payable", "borrowings", "convertible senior notes", "convertible senior notes, net", "convertible promissory note", "revolving credit facility", "term loan", "term loans", "bank loans", "長期借款", "长期借款", "應付債券", "应付债券", "長期負債", "长期负债"),
        exclude=("current portion", "current", "lease", "long-term payables", "long-term liabilities", "repayment", "proceeds", "payments", "interest payable", "to related"),
        sections=("noncurrent_liabilities",),
        section_optional_aliases=(
            "long-term borrowings", "long-term debt", "long-term debt, net", "long term debt", "bonds payable", "senior notes",
            "senior notes, net", "convertible senior notes", "convertible senior notes, net", "convertible promissory note",
            "revolving credit facility", "term loan", "term loans", "bank loans", "長期借款", "长期借款", "應付債券", "应付债券",
        ),
    ),
)

_CASH_FLOW_SPECS: tuple[FieldSpec, ...] = (
    FieldSpec(
        "operating_cash_flow", "cash_flow", "Operating Cash Flow",
        "Net cash provided by (used in) operating activities (signed).",
        aliases=(
            "net cash provided by operating activities", "net cash used in operating activities",
            "net cash provided by (used in) operating activities", "net cash (used in) provided by operating activities",
            "net cash generated from operating activities", "net cash generated from/(used in) operating activities",
            "net cash flows from operating activities", "net cash flows generated from operating activities",
            "net cash flows used in operating activities", "net cash flows provided by operating activities",
            "net cash inflow from operating activities", "net cash outflow from operating activities",
            "net cash from operating activities", "經營活動產生的現金流量淨額", "经营活动产生的现金流量净额",
            "經營活動所得現金淨額", "经营活动所得现金净额", "經營活動現金流量淨額",
        ),
        exclude=("before", "free cash flow", "margin"),
    ),
    FieldSpec(
        "investing_cash_flow", "cash_flow", "Investing Cash Flow",
        "Net cash provided by (used in) investing activities (signed).",
        aliases=(
            "net cash used in investing activities", "net cash provided by investing activities",
            "net cash provided by (used in) investing activities", "net cash (used in) provided by investing activities",
            "net cash generated from investing activities", "net cash generated from/(used in) investing activities",
            "net cash flows used in investing activities", "net cash flows from investing activities",
            "net cash flows generated from investing activities", "net cash outflow from investing activities",
            "net cash inflow from investing activities", "net cash from investing activities",
            "投資活動產生的現金流量淨額", "投资活动产生的现金流量净额", "投資活動所得現金淨額", "投资活动所得现金净额",
        ),
    ),
    FieldSpec(
        "financing_cash_flow", "cash_flow", "Financing Cash Flow",
        "Net cash provided by (used in) financing activities (signed).",
        aliases=(
            "net cash provided by financing activities", "net cash used in financing activities",
            "net cash provided by (used in) financing activities", "net cash (used in) provided by financing activities",
            "net cash generated from financing activities", "net cash generated from/(used in) financing activities",
            "net cash flows used in financing activities", "net cash flows from financing activities",
            "net cash flows generated from financing activities", "net cash outflow from financing activities",
            "net cash inflow from financing activities", "net cash from financing activities",
            "籌資活動產生的現金流量淨額", "筹资活动产生的现金流量净额", "融資活動產生的現金流量淨額",
        ),
    ),
    FieldSpec(
        "capital_expenditure", "cash_flow", "Capital Expenditure",
        "Cash purchases of property, plant and equipment (positive magnitude). Intangible asset additions are excluded unless reported within the same line item.",
        sign="expense_positive",
        aliases=("purchases of property and equipment", "purchase of property and equipment", "purchases of property, plant and equipment", "purchase of property, plant and equipment", "capital expenditures", "capital expenditure", "additions to property, plant and equipment", "payments for property, plant and equipment", "購建固定資產", "购建固定资产"),
        prefix_aliases=(
            "purchases of property and equipment", "purchase of property and equipment", "purchases of property, plant and equipment",
            "purchase of property, plant and equipment", "purchase of property, plant and equipment, land use rights",
            "purchase of/prepayments for property, plant and equipment", "payments for property, plant and equipment",
            "payments to acquire property, plant and equipment", "additions to property, plant and equipment",
            "acquisition of property and equipment", "購建固定資產", "购建固定资产",
        ),
        exclude=("proceeds", "included in", "accrued", "noncash", "non-cash", "supplemental", "disposal", "sale", "depreciation", "disposal group"),
    ),
    FieldSpec(
        "depreciation_and_amortization", "cash_flow", "Depreciation and Amortization",
        "Depreciation and amortization add-back reported in the cash flow statement (positive magnitude).",
        sign="expense_positive",
        aliases=("depreciation and amortization", "depreciation and amortisation", "depreciation & amortization", "depreciation & amortisation", "depreciation and amortization expense", "depreciation and amortisation expense", "折舊及攤銷", "折旧及摊销"),
        prefix_aliases=("depreciation and amortization", "depreciation and amortisation", "折舊及攤銷", "折旧及摊销"),
        exclude=("accumulated", "property", "right-of-use asset amortization", "lease"),
    ),
    FieldSpec(
        "dividends_paid", "cash_flow", "Dividends Paid",
        "Dividends paid to owners of the Company (positive magnitude). Dividends paid to non-controlling interests are excluded.",
        sign="expense_positive",
        aliases=("dividends paid", "dividend paid", "dividends paid to the company's shareholders", "dividends paid to shareholders", "dividends paid to shareholders of the company", "dividends paid to owners of the company", "dividends paid to equity holders of the company", "分配股利、利润或偿付利息支付的现金", "已付股息", "支付的股利"),
        prefix_aliases=("dividends paid to the company's shareholders", "dividends paid to shareholders", "dividends paid to owners"),
        exclude=("non-controlling", "noncontrolling", "minority", "subsidiary", "subsidiaries", "interest"),
    ),
    FieldSpec(
        "share_repurchases", "cash_flow", "Share Repurchases",
        "Cash paid to repurchase the Company's shares / treasury stock (positive magnitude). Tax withholding on share settlement and share-award scheme purchases are excluded.",
        sign="expense_positive",
        aliases=("repurchase of treasury stock", "repurchases of treasury stock", "purchases of treasury stock", "purchase of treasury stock", "payments for repurchase of shares", "payment for repurchase of shares", "purchases of shares", "purchase of shares", "repurchase of shares", "repurchases of shares", "payments for shares repurchase", "payment for shares repurchase", "buyback of shares", "repurchase of common stock", "payments for repurchase of common stock", "回購股份", "回购股份", "回購公司股份", "回购公司股份"),
        exclude=("share award", "withheld", "tax withholding", "employee", "option", "restricted", "settlement", "issuance"),
    ),
    FieldSpec(
        "net_change_in_cash", "cash_flow", "Net Change in Cash",
        "Net increase (decrease) in cash and cash equivalents (signed). Statements differ in whether the FX effect is included in this line; validation accepts either convention.",
        aliases=(
            "net increase (decrease) in cash and cash equivalents", "net increase/(decrease) in cash and cash equivalents",
            "net (decrease) increase in cash and cash equivalents", "net (decrease) increase in cash, cash equivalents and restricted cash",
            "net increase (decrease) in cash, cash equivalents and restricted cash", "net decrease in cash and cash equivalents",
            "net increase in cash and cash equivalents", "net decrease in cash, cash equivalents and restricted cash",
            "net increase in cash, cash equivalents and restricted cash", "現金及現金等價物淨增加額", "现金及现金等价物净增加额",
        ),
        exclude=("before", "effect of", "effects of", "exchange"),
    ),
    FieldSpec(
        "effect_of_exchange_rate_on_cash", "cash_flow", "Effect of Exchange Rate Changes on Cash",
        "Effect of foreign exchange rate changes on cash and cash equivalents (signed).",
        aliases=(
            "net effect of foreign exchange rate changes on cash, cash equivalents and restricted cash",
            "effect of foreign exchange rates on cash", "effect of exchange rate changes on cash and cash equivalents",
            "effects of exchange rate changes on cash and cash equivalents", "exchange (losses)/gains on cash and cash equivalents",
            "exchange gains/(losses) on cash and cash equivalents", "exchange (losses)/gains on cash", "effect of exchange rate changes on cash",
            "effect of foreign exchange rate changes on cash", "匯率變動對現金及現金等價物的影響", "汇率变动对现金及现金等价物的影响",
        ),
        prefix_aliases=("net effect of foreign exchange rate changes on cash", "effect of foreign exchange rate changes on cash", "effects of exchange rate changes on cash", "effect of exchange rate changes on cash", "exchange (losses)/gains on cash"),
        exclude=("beginning", "end of"),
    ),
    FieldSpec(
        "cash_beginning_of_period", "cash_flow", "Cash at Beginning of Period",
        "Cash and cash equivalents (including restricted cash where included in the reconciliation) at the beginning of the period.",
        aliases=(
            "cash, cash equivalents and restricted cash - beginning of period", "cash, cash equivalents and restricted cash, beginning of period",
            "cash and cash equivalents at beginning of the year", "cash and cash equivalents at the beginning of the year",
            "cash and cash equivalents at beginning of period", "cash and cash equivalents at the beginning of period",
            "cash and cash equivalents, beginning of year", "cash and cash equivalents, beginning of period",
            "cash and cash equivalents at beginning of year", "現金及現金等價物期初餘額", "现金及现金等价物期初余额",
        ),
    ),
    FieldSpec(
        "cash_end_of_period", "cash_flow", "Cash at End of Period",
        "Cash and cash equivalents (including restricted cash where included in the reconciliation) at the end of the period.",
        aliases=(
            "cash, cash equivalents and restricted cash - end of period", "cash, cash equivalents and restricted cash, end of period",
            "cash and cash equivalents at end of the year", "cash and cash equivalents at the end of the year",
            "cash and cash equivalents at end of period", "cash and cash equivalents at the end of period",
            "cash and cash equivalents, end of year", "cash and cash equivalents, end of period",
            "cash and cash equivalents at end of year", "現金及現金等價物期末餘額", "现金及现金等价物期末余额",
        ),
        exclude=("beginning",),
    ),
)

ALL_SPECS: tuple[FieldSpec, ...] = _INCOME_SPECS + _BALANCE_SPECS + _CASH_FLOW_SPECS
FIELD_SPECS: dict[str, FieldSpec] = {spec.name: spec for spec in ALL_SPECS}
SPECS_BY_STATEMENT: dict[str, tuple[FieldSpec, ...]] = {
    "income_statement": _INCOME_SPECS,
    "balance_sheet": _BALANCE_SPECS,
    "cash_flow": _CASH_FLOW_SPECS,
}

# Fields that are expected but may legitimately be unavailable.
CORE_FIELDS: tuple[str, ...] = tuple(spec.name for spec in ALL_SPECS)


# ---------------------------------------------------------------------------
# Matching
# ---------------------------------------------------------------------------

def _boundary_ok(label: str, prefix: str) -> bool:
    if not label.startswith(prefix):
        return False
    if len(label) == len(prefix):
        return True
    return label[len(prefix)] in " ,;:(-/&"


class _CompiledSpec:
    __slots__ = ("spec", "exact", "prefix", "regex", "exclude", "optional_exact")

    def __init__(self, spec: FieldSpec, extra_aliases: Iterable[str], extra_prefix: Iterable[str]):
        self.spec = spec
        exact = list(spec.aliases) + list(extra_aliases)
        prefix = list(spec.prefix_aliases) + list(extra_prefix)
        self.exact = tuple(dict.fromkeys(normalize_label(a) for a in exact if a))
        self.prefix = tuple(dict.fromkeys(normalize_label(a) for a in prefix if a))
        self.optional_exact = tuple(dict.fromkeys(normalize_label(a) for a in spec.section_optional_aliases))
        self.regex = tuple(re.compile(p) for p in spec.regex_aliases)
        self.exclude = tuple(normalize_label(x) for x in spec.exclude if x)


@lru_cache(maxsize=16)
def _compiled_for(adapter_key: str, statement: str) -> tuple[_CompiledSpec, ...]:
    from ..adapters import get_adapter  # local import to avoid a cycle

    adapter = get_adapter(adapter_key)
    compiled = []
    for spec in SPECS_BY_STATEMENT[statement]:
        extra_exact = adapter.extra_aliases.get(spec.name, ())
        extra_prefix = adapter.extra_prefix_aliases.get(spec.name, ())
        compiled.append(_CompiledSpec(spec, extra_exact, extra_prefix))
    return tuple(compiled)


def _match_compiled(compiled: _CompiledSpec, label: str, allow_optional: bool) -> tuple[str | None, str | None]:
    spec = compiled.spec
    for pattern in compiled.regex:
        if pattern.fullmatch(label):
            return spec.name, f"regex:{pattern.pattern}"
    for alias in compiled.exact:
        if label == alias:
            return spec.name, f"exact:{alias}"
    for alias in compiled.prefix:
        if _boundary_ok(label, alias):
            return spec.name, f"prefix:{alias}"
    if allow_optional:
        for alias in compiled.optional_exact:
            if label == alias:
                return spec.name, f"exact:{alias}"
            if _boundary_ok(label, alias):
                return spec.name, f"prefix:{alias}"
    return None, None


def match_field(
    statement_type: str,
    raw_label: str,
    section: str | None,
    adapter_key: str = "generic",
) -> MatchResult:
    """Map one normalized row label to a canonical field for a statement.

    Matching is context-aware: fields restricted to a balance sheet section
    (current vs non-current debt) only match in that section, or without a
    section when the label is explicitly long-term/current in wording.
    """
    if statement_type not in STATEMENT_TYPES or not raw_label:
        return MatchResult()
    label = normalize_label(raw_label)
    if not label:
        return MatchResult()
    subtotal = label.endswith(" (subtotal)")
    body = label[: -len(" (subtotal)")].strip() if subtotal else label
    specs = _compiled_for(adapter_key, statement_type)

    context_skipped: str | None = None
    for compiled in specs:
        spec = compiled.spec
        if any(ex in body for ex in compiled.exclude):
            continue
        if spec.sections is not None:
            in_section = section in spec.sections
            if not in_section:
                if section is None:
                    # Without section context only explicitly long-term/current
                    # labels declared in section_optional_aliases may match.
                    for alias in compiled.optional_exact:
                        if body == alias or _boundary_ok(body, alias):
                            method = f"exact:{alias}" if body == alias else f"prefix:{alias}"
                            if subtotal:
                                method = f"subtotal_{method}"
                            return MatchResult(spec.name, method)
                    generic, _ = _match_compiled(compiled, body, allow_optional=False)
                    if generic and context_skipped is None:
                        context_skipped = (
                            f"Row '{raw_label}' skipped for field '{spec.name}': label depends on balance sheet "
                            f"section context (no section header was found; expected one of {list(spec.sections)})."
                        )
                    continue
                # Wrong section: remember if the label would otherwise match.
                generic, _ = _match_compiled(compiled, body, allow_optional=False)
                if generic and context_skipped is None:
                    context_skipped = (
                        f"Row '{raw_label}' skipped for field '{spec.name}': label depends on balance sheet "
                        f"section context (found section '{section}'; expected one of {list(spec.sections)})."
                    )
                continue
            matched, method = _match_compiled(compiled, body, allow_optional=False)
            if matched:
                if subtotal:
                    method = f"subtotal_{method}"
                return MatchResult(matched, method)
            continue
        matched, method = _match_compiled(compiled, body, allow_optional=False)
        if matched:
            if subtotal:
                method = f"subtotal_{method}"
            return MatchResult(matched, method)
    return MatchResult(context_warning=context_skipped)
