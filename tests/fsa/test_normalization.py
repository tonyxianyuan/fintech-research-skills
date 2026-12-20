"""Normalization tests: labels, mapping, signs, units, periods, standards, provenance."""
from __future__ import annotations

import pytest

from helpers import base_payload, write_json

from financial_statement_analyzer import FinancialStatementAnalyzer
from financial_statement_analyzer.adapters import detect_accounting_standard, get_adapter
from financial_statement_analyzer.models import ParsedPage, RawRow, RawStatement
from financial_statement_analyzer.normalization import currency as currency_mod
from financial_statement_analyzer.normalization import periods as periods_mod
from financial_statement_analyzer.normalization.field_mapping import (
    FIELD_SPECS,
    match_field,
    normalize_label,
)
from financial_statement_analyzer.normalization.normalizer import normalize_statement


def _raw_row(label: str, values: list[float | None], section: str | None = None, raw_values=None) -> RawRow:
    return RawRow(
        label=label,
        values=list(values),
        raw_values=list(raw_values) if raw_values is not None else [str(v) for v in values],
        page=1,
        sheet=None,
        raw_line=label,
        section=section,
    )


def _raw_statement(statement_type: str, rows: list[RawRow], *, period_ids=("FY2025", "FY2024"), unit_scale=1000.0, currency="USD") -> RawStatement:
    periods = [
        {"id": pid, "fiscal_year": int(pid[2:]), "period_type": "annual", "end_date": f"{pid[2:]}-12-31", "is_calendar_year": True}
        for pid in period_ids
    ]
    return RawStatement(
        statement_type=statement_type,
        pages=[10],
        sheet_names=[],
        periods=periods,
        currency_code=currency,
        currency_symbol="$",
        currency_evidence="header token '$'",
        unit_label="thousands",
        unit_scale=unit_scale,
        unit_evidence="thousands",
        rows=rows,
        header_lines=["(in thousands)"],
        title=statement_type,
        warnings=[],
    )


# ---------------------------------------------------------------------------
# Label normalization and mapping
# ---------------------------------------------------------------------------

def test_normalize_label_unifies_case_punctuation_and_apostrophes():
    assert normalize_label("  Total Stockholders’  Deficit: ") == "total stockholders' deficit"
    assert normalize_label("– basic") == "basic"
    assert normalize_label("Revenue (Note 5)") == "revenue"
    assert normalize_label("Cash, cash equivalents and restricted cash – Beginning of period") == (
        "cash, cash equivalents and restricted cash - beginning of period"
    )


@pytest.mark.parametrize(
    "label, statement, expected",
    [
        ("Revenue", "income_statement", "revenue"),
        ("Total revenues", "income_statement", "revenue"),
        ("Net sales", "income_statement", "revenue"),
        ("Cost of revenues, diagnostics", "income_statement", "cost_of_revenue"),
        ("Cost of sales", "income_statement", "cost_of_revenue"),
        ("Selling, general and administrative", "income_statement", "selling_general_and_administrative_expenses"),
        ("Selling and marketing expenses", "income_statement", "selling_and_marketing_expenses"),
        ("General and administrative expenses", "income_statement", "general_and_administrative_expenses"),
        ("Research and development expense", "income_statement", "research_and_development_expenses"),
        ("Technology research and development", "income_statement", "research_and_development_expenses"),
        ("Loss from operations", "income_statement", "operating_income"),
        ("Operating profit", "income_statement", "operating_income"),
        ("Finance costs", "income_statement", "interest_expense"),
        ("Interest expense", "income_statement", "interest_expense"),
        ("Profit before income tax", "income_statement", "income_before_tax"),
        ("Benefit from (provision for) income taxes", "income_statement", "income_tax_expense"),
        ("Profit for the year", "income_statement", "net_income"),
        ("Net loss", "income_statement", "net_income"),
        ("Equity holders of the Company", "income_statement", "profit_attributable_to_owners"),
        ("Owners of the Company", "income_statement", "profit_attributable_to_owners"),
        ("Net loss per share, basic and diluted", "income_statement", "basic_eps"),
        ("Basic", "income_statement", "basic_eps"),
        ("Diluted", "income_statement", "diluted_eps"),
        ("Total assets", "balance_sheet", "total_assets"),
        ("Total Stockholders’ Deficit", "balance_sheet", "total_equity"),
        ("Total equity", "balance_sheet", "total_equity"),
        ("Total equity and liabilities", "balance_sheet", "total_liabilities_and_equity"),
        ("Total Liabilities and Stockholders’ Deficit", "balance_sheet", "total_liabilities_and_equity"),
        ("Total Liabilities, Convertible redeemable preferred stock, and Stockholders’ equity", "balance_sheet", "total_liabilities_and_equity"),
        ("Total current assets", "balance_sheet", "current_assets"),
        ("Current assets (subtotal)", "balance_sheet", "current_assets"),
        ("Cash and cash equivalents", "balance_sheet", "cash_and_cash_equivalents"),
        ("Short-term marketable debt securities", "balance_sheet", "short_term_investments"),
        ("Short-term investments measured at fair value through profit or loss", "balance_sheet", "short_term_investments"),
        ("Accounts receivable, net of allowances of $2,755", "balance_sheet", "accounts_receivable"),
        ("Trade and notes receivables", "balance_sheet", "accounts_receivable"),
        ("Inventories", "balance_sheet", "inventory"),
        ("Trade payables", "balance_sheet", "accounts_payable"),
        ("Convertible senior notes, net", "balance_sheet", "long_term_debt"),
        ("Revolving credit facility", "balance_sheet", "long_term_debt"),
        ("Net cash used in operating activities", "cash_flow", "operating_cash_flow"),
        ("Net cash generated from/(used in) financing activities", "cash_flow", "financing_cash_flow"),
        ("Purchase of/prepayments for property, plant and equipment, construction in progress and investment properties", "cash_flow", "capital_expenditure"),
        ("Purchase of property, plant and equipment, land use rights and intangible assets", "cash_flow", "capital_expenditure"),
        ("Purchases of property and equipment", "cash_flow", "capital_expenditure"),
        ("Payments for repurchase of shares", "cash_flow", "share_repurchases"),
        ("Payments for shares repurchase", "cash_flow", "share_repurchases"),
        ("Dividends paid to the Company’s shareholders", "cash_flow", "dividends_paid"),
        ("Net increase/(decrease) in cash and cash equivalents", "cash_flow", "net_change_in_cash"),
        ("Exchange (losses)/gains on cash and cash equivalents", "cash_flow", "effect_of_exchange_rate_on_cash"),
        ("Cash and cash equivalents at the beginning of the year", "cash_flow", "cash_beginning_of_period"),
        ("Cash, cash equivalents and restricted cash – End of period", "cash_flow", "cash_end_of_period"),
    ],
)
def test_field_mapping_english_labels(label, statement, expected):
    result = match_field(statement, label, None, "generic")
    assert result.field == expected, f"{label!r} -> {result}"


@pytest.mark.parametrize(
    "label, statement, expected",
    [
        ("收益", "income_statement", "revenue"),
        ("營業收入", "income_statement", "revenue"),
        ("营业收入", "income_statement", "revenue"),
        ("營業成本", "income_statement", "cost_of_revenue"),
        ("营业成本", "income_statement", "cost_of_revenue"),
        ("毛利", "income_statement", "gross_profit"),
        ("研发费用", "income_statement", "research_and_development_expenses"),
        ("銷售費用", "income_statement", "selling_and_marketing_expenses"),
        ("管理费用", "income_statement", "general_and_administrative_expenses"),
        ("营业利润", "income_statement", "operating_income"),
        ("财务费用", "income_statement", "interest_expense"),
        ("利润总额", "income_statement", "income_before_tax"),
        ("所得税费用", "income_statement", "income_tax_expense"),
        ("净利润", "income_statement", "net_income"),
        ("归属于母公司所有者的净利润", "income_statement", "profit_attributable_to_owners"),
        ("基本每股收益", "income_statement", "basic_eps"),
        ("稀释每股收益", "income_statement", "diluted_eps"),
        ("資產總值", "balance_sheet", "total_assets"),
        ("资产总额", "balance_sheet", "total_assets"),
        ("货币资金", "balance_sheet", "cash_and_cash_equivalents"),
        ("应收账款", "balance_sheet", "accounts_receivable"),
        ("存货", "balance_sheet", "inventory"),
        ("流动资产合计", "balance_sheet", "current_assets"),
        ("流动负债合计", "balance_sheet", "current_liabilities"),
        ("负债合计", "balance_sheet", "total_liabilities"),
        ("所有者权益合计", "balance_sheet", "total_equity"),
        ("经营活动产生的现金流量净额", "cash_flow", "operating_cash_flow"),
        ("经营活动所得现金净额", "cash_flow", "operating_cash_flow"),
        ("投资活动产生的现金流量净额", "cash_flow", "investing_cash_flow"),
        ("筹资活动产生的现金流量净额", "cash_flow", "financing_cash_flow"),
        ("购建固定资产、无形资产和其他长期资产支付的现金", "cash_flow", "capital_expenditure"),
    ],
)
def test_field_mapping_chinese_labels(label, statement, expected):
    result = match_field(statement, label, None, "cas")
    assert result.field == expected, f"{label!r} -> {result}"


def test_cas_adapter_adds_chinese_aliases_and_metadata():
    adapter = get_adapter("cas")
    assert adapter.standard == "CAS"
    assert adapter.limitations and any("baseline" in item for item in adapter.limitations)
    assert match_field("income_statement", "主营业务收入", None, "cas").field == "revenue"
    assert match_field("income_statement", "主营业务收入", None, "generic").field is None


def test_section_context_disambiguates_debt_lines():
    # Borrowings / notes payable are current or non-current depending on section.
    assert match_field("balance_sheet", "Borrowings", "current_liabilities", "hkfrs_ifrs").field == "short_term_debt"
    assert match_field("balance_sheet", "Borrowings", "noncurrent_liabilities", "hkfrs_ifrs").field == "long_term_debt"
    assert match_field("balance_sheet", "Notes payable", "current_liabilities", "hkfrs_ifrs").field == "short_term_debt"
    assert match_field("balance_sheet", "Notes payable", "noncurrent_liabilities", "hkfrs_ifrs").field == "long_term_debt"
    # Without section context, generic debt labels are skipped and reported with a warning.
    ambiguous = match_field("balance_sheet", "Borrowings", None, "hkfrs_ifrs")
    assert ambiguous.field is None
    assert ambiguous.context_warning and "section context" in ambiguous.context_warning
    # Explicitly long-term labels still map without a section header.
    assert match_field("balance_sheet", "Long-term debt, net", None, "hkfrs_ifrs").field == "long_term_debt"
    assert match_field("balance_sheet", "Convertible senior notes, net", None, "us_gaap").field == "long_term_debt"


def test_similar_terms_are_not_treated_as_equivalent():
    # Footing line must not be taken as total liabilities or equity.
    assert match_field("balance_sheet", "Total Liabilities and Stockholders’ Deficit", None, "us_gaap").field == "total_liabilities_and_equity"
    assert match_field("balance_sheet", "Total liabilities", None, "us_gaap").field == "total_liabilities"
    assert match_field("income_statement", "Deferred revenue", None, "generic").field is None
    assert match_field("income_statement", "Cost of revenue", None, "generic").field == "cost_of_revenue"
    assert match_field("income_statement", "Net income attributable to non-controlling interests", None, "generic").field is None
    assert match_field("balance_sheet", "Restricted cash", None, "generic").field == "restricted_cash"
    assert match_field("balance_sheet", "Cash and cash equivalents", None, "generic").field == "cash_and_cash_equivalents"
    assert match_field("income_statement", "Other comprehensive income", None, "generic").field is None
    assert match_field("income_statement", "Total comprehensive income", None, "generic").field is None
    assert match_field("income_statement", "Profit for the year", None, "generic").field == "net_income"
    assert match_field("cash_flow", "Cash paid for interest", None, "generic").field is None
    assert match_field("cash_flow", "Purchases of property and equipment accrued but not paid", None, "us_gaap").field is None
    assert match_field("cash_flow", "Dividends paid to non-controlling interests", None, "generic").field is None
    assert match_field("cash_flow", "Payments for shares purchased/withheld for share award schemes", None, "hkfrs_ifrs").field is None
    assert match_field("cash_flow", "Proceeds from sale of property and equipment", None, "generic").field is None


# ---------------------------------------------------------------------------
# Currency and unit normalization
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "text, code",
    [
        ("RMB’Million", "CNY"),
        ("RMB’000", "CNY"),
        ("(Expressed in Renminbi (\"RMB\"))", "CNY"),
        ("HK$'000", "HKD"),
        ("US$ in millions", "USD"),
    ],
)
def test_detect_currency_explicit_tokens(text, code):
    result = currency_mod.detect_currency(text)
    assert result["code"] == code
    assert result["evidence"]


def test_dollar_sign_requires_us_filing_context():
    assert currency_mod.detect_currency("(in thousands)", "$ 1,000", market=None)["code"] is None
    usd = currency_mod.detect_currency("(in thousands)", "$ 1,000", market="US")
    assert usd["code"] == "USD"
    assert "Form 10-K" in usd["evidence"]


@pytest.mark.parametrize(
    "text, label, scale",
    [
        ("(in thousands, except share data)", "thousands", 1000.0),
        ("RMB’000 RMB’000", "thousands", 1000.0),
        ("RMB’Million RMB’Million", "millions", 1_000_000.0),
        ("HK$'000", "thousands", 1000.0),
        ("(in millions)", "millions", 1_000_000.0),
        ("(in billions)", "billions", 1_000_000_000.0),
        ("單位：千元", "thousands", 1000.0),
        ("單位：百萬元", "millions", 1_000_000.0),
        ("單位：亿元", "hundred millions", 100_000_000.0),
    ],
)
def test_detect_unit_patterns(text, label, scale):
    result = currency_mod.detect_unit(text)
    assert result["detected"] is True
    assert result["label"] == label
    assert result["scale"] == scale


def test_detect_unit_unknown_is_flagged_not_assumed():
    result = currency_mod.detect_unit("Consolidated Balance Sheet")
    assert result["detected"] is False
    assert result["scale"] == 1.0


def test_parse_numeric_cell_conventions():
    assert currency_mod.parse_numeric_cell("1,234") == 1234.0
    assert currency_mod.parse_numeric_cell("(1,234)") == -1234.0
    assert currency_mod.parse_numeric_cell("$ (3.32)") == -3.32
    assert currency_mod.parse_numeric_cell("—") == 0.0
    assert currency_mod.parse_numeric_cell("") is None
    assert currency_mod.parse_numeric_cell(None) is None
    assert currency_mod.parse_numeric_cell("n/a") is None


# ---------------------------------------------------------------------------
# Periods
# ---------------------------------------------------------------------------

def test_detect_years_and_period_metadata():
    lines = ["As at 31 December 2025", "As at 31 December", "2025 2024", "Note RMB'Million RMB'Million"]
    years = periods_mod.detect_years_from_lines(lines)
    assert years == [2025, 2024]
    month_day = periods_mod.detect_month_day(lines)
    assert month_day == (12, 31)
    built = periods_mod.build_periods(years, "annual", month_day)
    assert built[0] == {
        "id": "FY2025", "fiscal_year": 2025, "period_type": "annual", "end_date": "2025-12-31", "is_calendar_year": True,
    }
    assert built[1]["id"] == "FY2024"
    assert built[1]["end_date"] == "2024-12-31"


def test_period_type_detection_distinguishes_durations():
    assert periods_mod.detect_period_type("Year Ended December 31, 2025") == "annual"
    assert periods_mod.detect_period_type("Three Months Ended March 31, 2025") == "quarter"
    assert periods_mod.detect_period_type("Six Months Ended June 30, 2025") == "half_year"
    assert periods_mod.build_period_id(2025, "quarter") == "Q2025"
    assert periods_mod.build_period_id(2025, "half_year") == "HY2025"


def test_month_day_ignores_invalid_dates():
    assert periods_mod.detect_month_day(["February 31, 2025"]) is None


# ---------------------------------------------------------------------------
# Accounting standard detection
# ---------------------------------------------------------------------------

def _pages(*texts: str) -> list[ParsedPage]:
    return [ParsedPage(number=index, text=text, lines=text.splitlines()) for index, text in enumerate(texts, start=1)]


def test_detect_accounting_standards_from_disclosures():
    us = detect_accounting_standard(_pages("cover", "in accordance with accounting principles generally accepted in the United States of America"))
    assert us["accounting_standard"] == "US GAAP"
    assert us["adapter_key"] == "us_gaap"
    assert us["evidence"] == [{"page": 2, "phrase": "accounting principles generally accepted in the United States"}]

    hkfrs = detect_accounting_standard(_pages("prepared in accordance with HKFRS"))
    assert hkfrs["accounting_standard"] == "HKFRS"
    assert hkfrs["adapter_key"] == "hkfrs_ifrs"

    ifrs = detect_accounting_standard(_pages("cover", "prepared in accordance with IFRS Accounting Standards"))
    assert ifrs["accounting_standard"] == "IFRS"
    assert ifrs["adapter_key"] == "hkfrs_ifrs"

    cas = detect_accounting_standard(_pages("按照企业会计准则编制"))
    assert cas["accounting_standard"] == "CAS"
    assert cas["adapter_key"] == "cas"

    unknown = detect_accounting_standard(_pages("no standard mentioned here"))
    assert unknown["accounting_standard"] == "unknown"
    assert unknown["adapter_key"] == "generic"
    assert unknown["warnings"]


def test_detect_accounting_standard_uses_earliest_disclosure_not_ticker():
    pages = _pages(
        "This annual report discusses IFRS in a risk factor on page one.",
        "Our financial statements comply with accounting principles generally accepted in the United States of America.",
    )
    result = detect_accounting_standard(pages)
    assert result["accounting_standard"] == "US GAAP"
    assert result["evidence"][0]["page"] == 2


def test_adapters_expose_presentation_notes_and_limitations():
    for key, standard in (("us_gaap", "US GAAP"), ("hkfrs_ifrs", "HKFRS/IFRS"), ("cas", "CAS")):
        adapter = get_adapter(key)
        assert adapter.standard == standard
        assert adapter.presentation_notes
        assert adapter.non_comparable_metrics
        assert adapter.limitations


# ---------------------------------------------------------------------------
# Sign conventions, scaling, dash/blank handling, provenance, derivations
# ---------------------------------------------------------------------------

def test_sign_conventions_and_scaling_in_normalizer():
    raw = _raw_statement(
        "income_statement",
        [
            _raw_row("Revenue", [982021, 739016], raw_values=["982,021", "739,016"]),
            _raw_row("Cost of revenues", [-329173, -311011], raw_values=["(329,173)", "(311,011)"]),
            _raw_row("Finance costs", [-15130, -11981], raw_values=["(15,130)", "(11,981)"]),
            _raw_row("Benefit from (provision for) income taxes", [51684, -266], raw_values=["51,684", "(266)"]),
            _raw_row("Profit for the year", [229801, 196467], raw_values=["229,801", "196,467"]),
        ],
    )
    normalized = normalize_statement(raw, get_adapter("hkfrs_ifrs"))
    fields = normalized["fields"]
    assert fields["revenue"]["values"] == {"FY2025": 982_021_000.0, "FY2024": 739_016_000.0}
    # Parenthesized expenses are stored as positive magnitudes.
    assert fields["cost_of_revenue"]["values"] == {"FY2025": 329_173_000.0, "FY2024": 311_011_000.0}
    assert fields["interest_expense"]["values"] == {"FY2025": 15_130_000.0, "FY2024": 11_981_000.0}
    source = fields["cost_of_revenue"]["provenance"]["FY2025"]["sources"][0]
    assert source["sign_adjusted"] is True
    assert source["value_before_scaling"] == 329173.0
    assert source["raw_value"] == "(329,173)"
    assert source["raw_unit"] == "thousands"
    assert source["unit_scale"] == 1000.0
    # "Benefit from" lines are signed so that positive = expense.
    assert fields["income_tax_expense"]["values"] == {"FY2025": -51_684_000.0, "FY2024": 266_000.0}
    # Gross profit derived from extracted revenue and cost of revenue.
    gross = fields["gross_profit"]
    assert gross["status"] == "derived"
    assert gross["values"]["FY2025"] == pytest.approx((982021 - 329173) * 1000.0)
    assert gross["provenance"]["FY2025"]["input_fields"] == ["revenue", "cost_of_revenue"]
    assert len(gross["provenance"]["FY2025"]["sources"]) == 2
    assert {s["field"] for s in gross["provenance"]["FY2025"]["sources"]} == {"revenue", "cost_of_revenue"}


def test_dash_is_zero_and_missing_stays_missing():
    raw = _raw_statement(
        "cash_flow",
        [
            _raw_row("Dividends paid", [0.0, 5625.0], raw_values=["—", "(5,625)"]),
            _raw_row("Share repurchases", [3040.0, 0.0], raw_values=["(3,040)", "—"]),
        ],
    )
    normalized = normalize_statement(raw, get_adapter("generic"))
    assert normalized["fields"]["dividends_paid"]["values"] == {"FY2025": 0.0, "FY2024": 5_625_000.0}
    source = normalized["fields"]["dividends_paid"]["provenance"]["FY2025"]["sources"][0]
    assert source["raw_value"] == "—"
    assert source["value_before_scaling"] == 0.0
    # A row with a blank period value yields no value for that period (never zero).
    raw_blank = _raw_statement("cash_flow", [_raw_row("Net cash used in investing activities", [None, -100.0], raw_values=["", "(100)"])])
    normalized_blank = normalize_statement(raw_blank, get_adapter("generic"))
    assert normalized_blank["fields"]["investing_cash_flow"]["values"] == {"FY2024": -100_000.0}
    assert "FY2025" not in normalized_blank["fields"]["investing_cash_flow"]["provenance"]


def test_eps_is_not_scaled_by_reporting_unit():
    raw = _raw_statement(
        "income_statement",
        [
            _raw_row("Revenue", [1000.0, 800.0]),
            _raw_row("Net loss per share, basic and diluted", [-3.32, -3.56], raw_values=["(3.32)", "(3.56)"]),
        ],
    )
    normalized = normalize_statement(raw, get_adapter("us_gaap"))
    assert normalized["fields"]["basic_eps"]["values"] == {"FY2025": -3.32, "FY2024": -3.56}
    assert normalized["fields"]["diluted_eps"]["values"] == {"FY2025": -3.32, "FY2024": -3.56}


def test_combined_basic_and_diluted_eps_maps_to_both_fields():
    raw = _raw_statement(
        "income_statement",
        [_raw_row("Net loss per share attributable to common shareholders, basic and diluted", [-1.41, -6.23])],
    )
    normalized = normalize_statement(raw, get_adapter("us_gaap"))
    assert normalized["fields"]["basic_eps"]["values"] == {"FY2025": -1.41, "FY2024": -6.23}
    assert normalized["fields"]["diluted_eps"]["values"] == {"FY2025": -1.41, "FY2024": -6.23}


def test_sum_aggregation_and_duplicate_single_mapping_warning():
    raw = _raw_statement(
        "balance_sheet",
        [
            _raw_row("Cash and cash equivalents", [10.0, 8.0]),
            _raw_row("Cash and cash equivalents", [11.0, 9.0]),
            _raw_row("Short-term investments measured at amortized cost", [100.0, 80.0], section="current_assets"),
            _raw_row("Short-term investments measured at fair value", [50.0, 40.0], section="current_assets"),
        ],
    )
    normalized = normalize_statement(raw, get_adapter("generic"))
    assert normalized["fields"]["cash_and_cash_equivalents"]["values"] == {"FY2025": 10_000.0, "FY2024": 8_000.0}
    assert any("matched 2 rows" in warning for warning in normalized["warnings"])
    investments = normalized["fields"]["short_term_investments"]
    assert investments["values"] == {"FY2025": 150_000.0, "FY2024": 120_000.0}
    assert investments["provenance"]["FY2025"]["aggregation"] == "sum"
    assert len(investments["provenance"]["FY2025"]["sources"]) == 2


def test_total_debt_derivation_and_context_warning():
    rows = [
        _raw_row("Borrowings", [100.0, 80.0], section=None),  # no section context -> skipped with warning
        _raw_row("Short-term borrowings", [50.0, 40.0], section="current_liabilities"),
        _raw_row("Long-term debt", [300.0, 250.0], section="noncurrent_liabilities"),
    ]
    normalized = normalize_statement(_raw_statement("balance_sheet", rows), get_adapter("hkfrs_ifrs"))
    fields = normalized["fields"]
    assert "borrowings" not in fields  # raw label is not a key
    assert fields["short_term_debt"]["values"] == {"FY2025": 50_000.0, "FY2024": 40_000.0}
    assert fields["long_term_debt"]["values"] == {"FY2025": 300_000.0, "FY2024": 250_000.0}
    assert fields["total_debt"]["status"] == "derived"
    assert fields["total_debt"]["values"] == {"FY2025": 350_000.0, "FY2024": 290_000.0}
    assert any("section context" in warning for warning in normalized["warnings"])


def test_operating_expenses_derived_only_from_two_or_more_components():
    two_components = normalize_statement(
        _raw_statement(
            "income_statement",
            [
                _raw_row("Selling, general and administrative", [-200.0, -180.0]),
                _raw_row("Research and development", [-100.0, -90.0]),
            ],
        ),
        get_adapter("us_gaap"),
    )
    assert two_components["fields"]["operating_expenses"]["status"] == "derived"
    assert two_components["fields"]["operating_expenses"]["values"] == {"FY2025": 300_000.0, "FY2024": 270_000.0}
    one_component = normalize_statement(
        _raw_statement("income_statement", [_raw_row("Selling and marketing expenses", [-200.0, -180.0])]),
        get_adapter("generic"),
    )
    assert "operating_expenses" not in one_component["fields"]


def test_reported_gross_profit_is_not_overwritten_by_derivation():
    normalized = normalize_statement(
        _raw_statement(
            "income_statement",
            [
                _raw_row("Revenue", [1000.0, 800.0]),
                _raw_row("Cost of revenue", [-600.0, -500.0]),
                _raw_row("Gross profit", [400.0, 300.0]),
            ],
        ),
        get_adapter("generic"),
    )
    assert normalized["fields"]["gross_profit"]["status"] == "extracted"
    assert normalized["fields"]["gross_profit"]["values"] == {"FY2025": 400_000.0, "FY2024": 300_000.0}


def test_unmapped_rows_are_recorded_not_forced():
    normalized = normalize_statement(
        _raw_statement(
            "income_statement",
            [
                _raw_row("Revenue", [1000.0, 800.0]),
                _raw_row("Share of profit of associates", [20.0, 15.0]),
            ],
        ),
        get_adapter("generic"),
    )
    assert "share_of_profit_of_associates" not in normalized["fields"]
    assert normalized["unmapped_row_count"] == 1
    assert normalized["unmapped_labels"] == [{"label": "Share of profit of associates", "row_count": 1}]


def test_normalized_payload_field_status_defaults_and_provenance(tmp_path, analyzer):
    payload = base_payload()
    path = write_json(tmp_path, "payload.json", payload)
    result = analyzer.analyze(path)
    field = result["statements"]["income_statement"]["fields"]["revenue"]
    assert field["status"] == "provided"
    assert field["values"] == {"FY2025": 1000.0, "FY2024": 800.0}
    assert field["provenance"]["FY2025"]["mapping_method"] == "provided_json"


# ---------------------------------------------------------------------------
# Regression tests for audit remediation
# ---------------------------------------------------------------------------

def test_tax_expense_sign_is_standardized_and_reported_values_preserved():
    raw = _raw_statement(
        "income_statement",
        [_raw_row("Income tax expense", [-47448, 1200], raw_values=["(47,448)", "1,200"])],
    )
    normalized = normalize_statement(raw, get_adapter("hkfrs_ifrs"))
    tax = normalized["fields"]["income_tax_expense"]
    assert tax["values"] == {"FY2025": 47_448_000.0, "FY2024": 1_200_000.0}
    expense_source = tax["provenance"]["FY2025"]["sources"][0]
    assert expense_source["raw_value"] == "(47,448)"
    assert expense_source["reported_value"] == -47448.0
    assert expense_source["value_before_scaling"] == 47448.0
    assert expense_source["sign_adjusted"] is True

    guardant = normalize_statement(
        _raw_statement(
            "income_statement",
            [_raw_row("(Benefit from) provision for income taxes", [-1263, 1284], raw_values=["(1,263)", "1,284"])],
        ),
        get_adapter("us_gaap"),
    )
    assert guardant["fields"]["income_tax_expense"]["values"] == {"FY2025": -1_263_000.0, "FY2024": 1_284_000.0}


def test_ifrs_parenthesized_tax_expense_is_positive_expense():
    raw = _raw_statement(
        "income_statement",
        [_raw_row("Income tax expense", [-47448, -45018], raw_values=["(47,448)", "(45,018)"])],
    )
    normalized = normalize_statement(raw, get_adapter("hkfrs_ifrs"))
    tax = normalized["fields"]["income_tax_expense"]
    assert tax["values"] == {"FY2025": 47_448_000.0, "FY2024": 45_018_000.0}
    assert tax["provenance"]["FY2025"]["sources"][0]["reported_value"] == -47448.0


def test_us_gaap_tax_benefit_lines_remain_negative():
    raw = _raw_statement(
        "income_statement",
        [
            _raw_row("Benefit from (provision for) income taxes", [51684, -266], raw_values=["51,684", "(266)"]),
        ],
    )
    normalized = normalize_statement(raw, get_adapter("us_gaap"))
    assert normalized["fields"]["income_tax_expense"]["values"] == {"FY2025": -51_684_000.0, "FY2024": 266_000.0}


def test_duplicate_rows_in_aggregated_fields_are_not_double_counted():
    raw = _raw_statement(
        "income_statement",
        [
            _raw_row("Revenue", [1000.0, 900.0]),
            _raw_row("Cost of revenue", [-600.0, -500.0]),
            _raw_row("Cost of revenue", [-600.0, -500.0]),
        ],
    )
    normalized = normalize_statement(raw, get_adapter("us_gaap"))
    assert normalized["fields"]["cost_of_revenue"]["values"] == {"FY2025": 600_000.0, "FY2024": 500_000.0}
    assert any("matched repeated label 'Cost of revenue'" in warning and "double-counting" in warning
               for warning in normalized["warnings"])
    assert normalized["fields"]["gross_profit"]["values"] == {"FY2025": 400_000.0, "FY2024": 400_000.0}


def test_genuine_distinct_components_are_still_summed():
    raw = _raw_statement(
        "income_statement",
        [
            _raw_row("Cost of revenues, diagnostics", [-386102.0, -243467.0]),
            _raw_row("Cost of revenues, data and applications", [-87790.0, -68818.0]),
        ],
    )
    normalized = normalize_statement(raw, get_adapter("us_gaap"))
    assert normalized["fields"]["cost_of_revenue"]["values"]["FY2025"] == (386102 + 87790) * 1000.0
    assert len(normalized["fields"]["cost_of_revenue"]["provenance"]["FY2025"]["sources"]) == 2


def test_total_debt_missing_component_is_flagged_not_silently_zeroed():
    raw = _raw_statement(
        "balance_sheet",
        [_raw_row("Long-term debt", [300.0, 250.0], section="noncurrent_liabilities")],
    )
    normalized = normalize_statement(raw, get_adapter("us_gaap"))
    total = normalized["fields"]["total_debt"]
    assert total["values"] == {"FY2025": 300_000.0, "FY2024": 250_000.0}
    assert total["status"] == "derived"
    assert total["incomplete"] is True
    assert total["missing_components"] == ["short_term_debt"]
    assert "not measured as zero" in total["description"]
    assert any("short_term_debt was not reported" in warning and "not measured as zero" in warning
               for warning in normalized["warnings"])


def test_derived_total_debt_with_both_components_is_complete():
    raw = _raw_statement(
        "balance_sheet",
        [
            _raw_row("Short-term borrowings", [50.0, 40.0], section="current_liabilities"),
            _raw_row("Long-term debt", [300.0, 250.0], section="noncurrent_liabilities"),
        ],
    )
    normalized = normalize_statement(raw, get_adapter("us_gaap"))
    assert normalized["fields"]["total_debt"]["values"] == {"FY2025": 350_000.0, "FY2024": 290_000.0}
    assert "incomplete" not in normalized["fields"]["total_debt"]


def test_operating_expenses_include_other_operating_expense_and_prefer_reported_total():
    rows = [
        _raw_row("Research and development expense", [-364191.0, -347753.0]),
        _raw_row("Sales and marketing expense", [-494661.0, -364935.0]),
        _raw_row("General and administrative expense", [-211410.0, -180123.0]),
        _raw_row("Other operating expense", [-83400.0, 0.0], raw_values=["(83,400)", "—"]),
    ]
    normalized = normalize_statement(_raw_statement("income_statement", rows), get_adapter("us_gaap"))
    fields = normalized["fields"]
    assert fields["other_operating_expenses"]["values"] == {"FY2025": 83_400_000.0, "FY2024": 0.0}
    assert fields["operating_expenses"]["values"] == {
        "FY2025": (364191 + 494661 + 211410 + 83400) * 1000.0,
        "FY2024": (347753 + 364935 + 180123) * 1000.0,
    }
    direct = normalize_statement(
        _raw_statement(
            "income_statement",
            [
                _raw_row("Research and development expense", [-100.0, -90.0]),
                _raw_row("Selling, general and administrative expenses", [-200.0, -180.0]),
                _raw_row("Total operating expenses", [-350.0, -310.0]),
            ],
        ),
        get_adapter("us_gaap"),
    )
    assert direct["fields"]["operating_expenses"]["status"] == "extracted"
    assert direct["fields"]["operating_expenses"]["values"] == {"FY2025": 350_000.0, "FY2024": 310_000.0}


def test_derived_provenance_has_consistent_method_fields():
    raw = _raw_statement(
        "income_statement",
        [
            _raw_row("Revenue", [1000.0, 800.0]),
            _raw_row("Cost of revenue", [-600.0, -500.0]),
        ],
    )
    normalized = normalize_statement(raw, get_adapter("generic"))
    provenance = normalized["fields"]["gross_profit"]["provenance"]["FY2025"]
    assert provenance["status"] == "derived"
    assert provenance["mapping_method"] == "derived"
    assert provenance["aggregation"] == "derived"
    assert provenance["formula"]
    assert provenance["input_fields"] == ["revenue", "cost_of_revenue"]


def test_periods_comparable_requires_consecutive_year_and_same_type():
    annual_2025 = {"id": "FY2025", "fiscal_year": 2025, "period_type": "annual"}
    annual_2024 = {"id": "FY2024", "fiscal_year": 2024, "period_type": "annual"}
    annual_2023 = {"id": "FY2023", "fiscal_year": 2023, "period_type": "annual"}
    quarter_2025 = {"id": "Q2025", "fiscal_year": 2025, "period_type": "quarter"}
    assert periods_mod.periods_comparable(annual_2025, annual_2024) is True
    assert periods_mod.periods_comparable(annual_2025, annual_2023) is False
    assert periods_mod.periods_comparable(annual_2025, quarter_2025) is False
    assert periods_mod.prior_comparable_period(annual_2025, [annual_2023, annual_2024, quarter_2025]) == annual_2024
    assert periods_mod.prior_comparable_period(annual_2024, [annual_2024, quarter_2025]) is None
