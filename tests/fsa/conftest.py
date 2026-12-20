"""Session-scoped synthetic fixtures for the Financial Statement Analyzer suite."""
from __future__ import annotations

import pytest

from helpers import write_json  # noqa: F401  (also sets sys.path)

from financial_statement_analyzer import FinancialStatementAnalyzer


@pytest.fixture(scope="session")
def analyzer() -> FinancialStatementAnalyzer:
    return FinancialStatementAnalyzer()


@pytest.fixture(scope="session")
def csv_files(tmp_path_factory) -> dict[str, "object"]:
    directory = tmp_path_factory.mktemp("csv_statements")
    income = directory / "income.csv"
    income.write_text(
        "Income Statement,,\n"
        "(in thousands),,\n"
        "Year Ended December 31,,\n"
        ",Note,2025,2024\n"
        'Revenue,5,"1,000","800"\n'
        "Cost of sales,,(600),(500)\n"
        'Selling, general and administrative expenses,,"(200)","(180)"\n'
        "Operating income,,200,120\n"
        "Interest expense,,(20),(15)\n"
        "Income before income taxes,,180,105\n"
        "Income tax expense,,(40),(25)\n"
        "Net income,,140,80\n"
        "Basic EPS,,1.40,0.80\n"
        "Diluted EPS,,1.35,0.78\n",
        encoding="utf-8",
    )
    balance = directory / "balance.csv"
    balance.write_text(
        "Balance Sheet,,\n"
        "USD thousands,,\n"
        "As of December 31,,\n"
        ",Note,2025,2024\n"
        "Assets,,\n"
        "Current assets,,\n"
        "Cash and cash equivalents,,300,250\n"
        '"Accounts receivable, net",,150,120\n'
        "Inventory,,100,90\n"
        "Total current assets,,550,460\n"
        '"Property, plant and equipment, net",,450,400\n'
        "Total assets,,1000,860\n"
        "Liabilities and stockholders' equity,,\n"
        "Current liabilities,,\n"
        "Accounts payable,,120,100\n"
        "Short-term borrowings,,50,40\n"
        "Total current liabilities,,170,140\n"
        "Long-term debt,,300,250\n"
        "Total liabilities,,470,390\n"
        "Stockholders' equity,,\n"
        "Total stockholders' equity,,530,470\n",
        encoding="utf-8",
    )
    cash = directory / "cash_flow.csv"
    cash.write_text(
        "Consolidated Statements of Cash Flows,,\n"
        "USD thousands,,\n"
        "Year Ended December 31,,\n"
        ",2025,2024\n"
        "Net cash provided by operating activities,,180,150\n"
        "Net cash used in investing activities,,(70),(60)\n"
        "Net cash used in financing activities,,(40),(30)\n"
        "Purchases of property and equipment,,(50),(45)\n"
        "Net increase in cash and cash equivalents,,70,60\n"
        "Cash and cash equivalents at beginning of year,,230,170\n"
        "Cash and cash equivalents at end of year,,300,230\n",
        encoding="utf-8",
    )
    return {"dir": directory, "income": income, "balance": balance, "cash_flow": cash}


@pytest.fixture
def single_statement_json(tmp_path):
    def _write(payload: dict, name: str = "statement.json"):
        return write_json(tmp_path, name, payload)

    return _write
