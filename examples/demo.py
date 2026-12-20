#!/usr/bin/env python3
"""Demonstrate the Financial Calculator Python API.

Run from the repository root:

    python examples/demo.py
"""
from __future__ import annotations

import json
import pathlib
import sys

SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "skills" / "financial-calculator" / "scripts"
sys.path.insert(0, str(SCRIPTS))

from financial_calculator import (  # noqa: E402
    Calculator,
    AmbiguousSolutionError,
    irr,
    npv,
)


def show(title: str, payload: dict) -> None:
    print(f"\n=== {title} ===")
    print(json.dumps(payload["result"], indent=2))


def main() -> None:
    show("NPV at 10% of [-100, 60, 60]", npv([-100, 60, 60], 0.10))
    show("IRR of [-100, 60, 60]", irr([-100, 60, 60]))

    print("\n=== Ambiguous IRR ===")
    try:
        irr([-100, 230, -132])
    except AmbiguousSolutionError as exc:
        print(exc.message)
        print(json.dumps(exc.details, indent=2))

    show(
        "WACC with rates supplied as percentages",
        Calculator.calculate(
            "wacc",
            {
                "equity_value": 600,
                "debt_value": 400,
                "cost_of_equity": 12,
                "cost_of_debt": 8,
                "tax_rate": 0.30,
            },
            rate_unit="percent",
        ),
    )
    show(
        "Bond price (5-year, 8% annual coupon, 6% yield)",
        Calculator.calculate(
            "bond_price",
            {"face_value": 1000, "coupon_rate": 0.08, "ytm": 0.06, "years_to_maturity": 5},
        ),
    )
    show(
        "Dated bond price (settled between coupons, actual/actual)",
        Calculator.calculate(
            "bond_price_on_date",
            {
                "face_value": 1000,
                "coupon_rate": 0.06,
                "settlement_date": "2026-07-01",
                "maturity_date": "2028-10-01",
                "ytm": 0.05,
                "coupons_per_year": 2,
            },
        ),
    )
    show(
        "MIRR for non-conventional cash flows",
        Calculator.calculate(
            "mirr",
            {"cash_flows": [-100, 230, -132], "finance_rate": 0.10, "reinvestment_rate": 0.12},
        ),
    )
    show(
        "Batch ratios with partial inputs",
        Calculator.calculate(
            "financial_ratios",
            {
                "inputs": {
                    "revenue": 1000,
                    "cost_of_goods_sold": 600,
                    "net_income": 120,
                    "total_assets": 2000,
                }
            },
        ),
    )


if __name__ == "__main__":
    main()
