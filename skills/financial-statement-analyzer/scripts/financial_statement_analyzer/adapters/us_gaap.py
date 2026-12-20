"""US GAAP terminology adapter."""
from __future__ import annotations

from .base import StandardAdapter

ADAPTER = StandardAdapter(
    key="us_gaap",
    standard="US GAAP",
    extra_aliases={
        "revenue": ("revenues", "net sales", "total net revenue", "total revenues", "net revenues"),
        "cost_of_revenue": ("cost of revenues", "cost of products sold", "cost of services"),
        "operating_income": ("operating loss", "loss from operations", "income (loss) from operations"),
        "total_equity": (
            "total stockholders' equity", "total stockholders' deficit", "total shareholders' equity",
            "total shareholders' deficit", "total stockholders' equity (deficit)", "total shareholders' equity (deficit)",
        ),
        "total_liabilities_and_equity": ("total liabilities and stockholders' equity", "total liabilities and stockholders' deficit"),
        "short_term_investments": ("short-term marketable debt securities", "marketable equity securities"),
        "operating_cash_flow": ("net cash used in operating activities", "net cash provided by operating activities"),
        "investing_cash_flow": ("net cash used in investing activities", "net cash (used in) provided by investing activities"),
        "financing_cash_flow": ("net cash provided by (used in) financing activities",),
        "share_repurchases": ("repurchase of treasury stock", "purchase of treasury stock"),
        "depreciation_and_amortization": ("depreciation and amortization",),
    },
    extra_prefix_aliases={
        "capital_expenditure": ("purchases of property and equipment", "purchase of property and equipment"),
        "short_term_investments": ("short-term marketable", "marketable equity securities"),
    },
    presentation_notes=(
        "US GAAP statements typically present expenses by function: cost of revenue, research and development, selling and administrative.",
        "Stockholders' equity may be a deficit (negative); the reported sign is preserved.",
        "Income tax is kept signed so that positive means expense and negative means benefit.",
        "Form 10-K reports present Item 7 (MD&A) before Item 8 (Financial Statements).",
    ),
    non_comparable_metrics=(
        "Research and development is often a separate line under US GAAP; issuers without an R&D line have no extracted value.",
        "Operating income is used as the EBIT proxy; other operating items may be included in the reported subtotal.",
        "Lease liabilities are excluded from total_debt in this analyzer.",
    ),
    limitations=(
        "US GAAP terminology varies by issuer (for example 'net revenue' vs 'total revenues'); unmapped labels are left unmapped instead of being forced onto a field.",
        "Finance lease liabilities and operating lease liabilities are not treated as debt.",
    ),
)
