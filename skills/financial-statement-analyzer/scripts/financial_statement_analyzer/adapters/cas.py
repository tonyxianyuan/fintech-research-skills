"""CAS (China Accounting Standards) baseline adapter.

This adapter documents a testable baseline for the most common CAS statement
line items in Simplified and Traditional Chinese. It does not claim complete
coverage of every CAS disclosure or measurement difference.
"""
from __future__ import annotations

from .base import StandardAdapter

ADAPTER = StandardAdapter(
    key="cas",
    standard="CAS",
    extra_aliases={
        "revenue": ("营业收入", "營業收入", "主营业务收入", "主營業務收入", "营业总收入", "營業總收入"),
        "cost_of_revenue": ("营业成本", "營業成本", "主营业务成本", "主營業務成本"),
        "gross_profit": ("毛利",),
        "research_and_development_expenses": ("研发费用", "研發費用"),
        "selling_and_marketing_expenses": ("销售费用", "銷售費用"),
        "general_and_administrative_expenses": ("管理费用", "管理費用"),
        "operating_income": ("营业利润", "營業利潤"),
        "interest_expense": ("财务费用", "財務費用", "利息支出", "利息费用", "利息費用"),
        "income_before_tax": ("利润总额", "利潤總額"),
        "income_tax_expense": ("所得税费用", "所得稅費用"),
        "net_income": ("净利润", "淨利潤"),
        "profit_attributable_to_owners": ("归属于母公司所有者的净利润", "歸屬於母公司所有者的淨利潤", "归属于母公司股东的净利润"),
        "basic_eps": ("基本每股收益",),
        "diluted_eps": ("稀释每股收益", "稀釋每股收益"),
        "cash_and_cash_equivalents": ("货币资金", "貨幣資金"),
        "accounts_receivable": ("应收账款", "應收賬款", "应收票据", "應收票據"),
        "inventory": ("存货", "存貨"),
        "current_assets": ("流动资产合计", "流動資產合計"),
        "non_current_assets": ("非流动资产合计", "非流動資產合計"),
        "total_assets": ("资产总计", "資產總計", "资产总额", "資產總額"),
        "accounts_payable": ("应付账款", "應付賬款"),
        "short_term_debt": ("短期借款", "应付票据", "應付票據"),
        "long_term_debt": ("长期借款", "長期借款", "应付债券", "應付債券"),
        "current_liabilities": ("流动负债合计", "流動負債合計"),
        "non_current_liabilities": ("非流动负债合计", "非流動負債合計"),
        "total_liabilities": ("负债合计", "負債合計"),
        "total_equity": ("所有者权益合计", "所有者權益合計", "股东权益合计", "股東權益合計"),
        "operating_cash_flow": ("经营活动产生的现金流量净额", "經營活動產生的現金流量淨額"),
        "investing_cash_flow": ("投资活动产生的现金流量净额", "投資活動產生的現金流量淨額"),
        "financing_cash_flow": ("筹资活动产生的现金流量净额", "籌資活動產生的現金流量淨額"),
        "capital_expenditure": ("购建固定资产、无形资产和其他长期资产支付的现金", "購建固定資產、無形資產和其他長期資產支付的現金"),
        "dividends_paid": ("分配股利、利润或偿付利息支付的现金", "分配股利、利潤或償付利息支付的現金"),
    },
    extra_prefix_aliases={
        "capital_expenditure": ("购建固定资产", "購建固定資產"),
        "revenue": ("营业收入", "營業收入"),
    },
    presentation_notes=(
        "CAS statements are presented in Chinese with a standard line order: 营业收入, 营业成本, 税金及附加, 销售费用, 管理费用, 研发费用, 财务费用, 营业利润, 利润总额, 净利润.",
        "Amounts are commonly reported in 元 (units), 千元 (thousands), 万元 (ten thousands) or 百万元 (millions); only 千元, 百万元 and 亿元 scales are auto-detected, so 万元 reports must state the unit explicitly or be converted by the caller.",
        "Basic and diluted EPS are usually expressed in RMB per share.",
    ),
    non_comparable_metrics=(
        "CAS 财务费用 (finance expenses) is used as the interest expense proxy; it can include bank charges and exchange differences.",
        "CAS subtotals 营业总收入 and 营业总成本 mix operating and non-operating items; they are not treated as revenue or cost of revenue unless explicitly mapped.",
        "营业利润 under CAS is measured after investment income and fair value changes, which differs from US GAAP operating income.",
    ),
    limitations=(
        "CAS adapter is a documented baseline for common line items; it does not cover every CAS presentation difference (for example government grants, deferred tax presentation or segment disclosures).",
        "万元 (ten thousands) unit labels are not auto-scaled to avoid silent factor-of-ten errors.",
        "Lease liabilities are excluded from total_debt in this analyzer.",
    ),
)
