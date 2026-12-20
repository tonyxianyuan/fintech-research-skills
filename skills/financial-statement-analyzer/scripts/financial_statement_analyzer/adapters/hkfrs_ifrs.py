"""HKFRS / IFRS terminology adapter.

HKFRS is fully converged with IFRS, so one adapter serves both standards. The
reported standard label (HKFRS or IFRS) is still detected separately from the
document disclosures.
"""
from __future__ import annotations

from .base import StandardAdapter

ADAPTER = StandardAdapter(
    key="hkfrs_ifrs",
    standard="HKFRS/IFRS",
    extra_aliases={
        "revenue": ("turnover", "revenue from contracts with customers", "revenues"),
        "cost_of_revenue": ("cost of sales", "cost of revenues"),
        "operating_income": ("operating profit", "profit from operations", "loss from operations"),
        "interest_expense": ("finance costs", "finance cost"),
        "income_before_tax": ("profit before taxation", "profit before income tax"),
        "income_tax_expense": ("income tax expense", "taxation"),
        "net_income": ("profit for the year", "profit for the period"),
        "profit_attributable_to_owners": (
            "profit attributable to equity holders of the company", "profit attributable to owners of the company",
            "equity holders of the company", "owners of the company",
        ),
        "total_equity": ("total equity",),
        "equity_attributable_to_owners": (
            "equity attributable to equity holders of the company", "equity attributable to owners of the company",
        ),
        "current_assets": ("current assets (subtotal)",),
        "non_current_assets": ("non-current assets (subtotal)",),
        "current_liabilities": ("current liabilities (subtotal)",),
        "non_current_liabilities": ("non-current liabilities (subtotal)",),
        "short_term_debt": ("borrowings", "notes payable"),
        "long_term_debt": ("borrowings", "notes payable"),
        "operating_cash_flow": (
            "net cash flows generated from operating activities", "net cash flows used in operating activities",
            "net cash generated from operating activities",
        ),
        "investing_cash_flow": ("net cash flows used in investing activities",),
        "financing_cash_flow": ("net cash flows used in financing activities", "net cash generated from/(used in) financing activities"),
        "capital_expenditure": ("purchase of/prepayments for property, plant and equipment",),
        "share_repurchases": ("payments for repurchase of shares", "payments for shares repurchase"),
        "dividends_paid": ("dividends paid to the company's shareholders",),
        "net_change_in_cash": ("net increase/(decrease) in cash and cash equivalents",),
        "effect_of_exchange_rate_on_cash": ("exchange (losses)/gains on cash and cash equivalents",),
    },
    extra_prefix_aliases={
        "capital_expenditure": (
            "purchase of/prepayments for property, plant and equipment",
            "purchase of property, plant and equipment, land use rights",
        ),
        "short_term_investments": ("short-term investments",),
        "dividends_paid": ("dividends paid to the company's shareholders",),
    },
    presentation_notes=(
        "IFRS/HKFRS statements commonly present expenses by nature (for example cost of revenues, selling and marketing expenses) with finance costs shown separately from operating profit.",
        "Profit for the year is often followed by attribution to owners of the Company and non-controlling interests.",
        "Expenses printed in parentheses are normalized to positive expense magnitudes for cost, interest, dividend and repurchase fields.",
        "HKFRS is fully converged with IFRS; both use the hkfrs_ifrs adapter.",
    ),
    non_comparable_metrics=(
        "Finance costs are used as the interest expense proxy; they may include bank charges and other financing items.",
        "Share of profit of associates and joint ventures and fair value gains sit outside operating profit for many IFRS issuers, so operating profit comparability differs from US GAAP.",
        "Research and development is not always presented as a separate line for IFRS/HKFRS issuers.",
    ),
    limitations=(
        "IFRS does not prescribe a fixed operating profit subtotal; the reported operating profit line is used as EBIT without adjustment.",
        "Filers may report in a currency other than their listing currency; reporting currency is detected from the statements and never assumed from the exchange.",
        "Lease liabilities are excluded from total_debt in this analyzer.",
    ),
)
