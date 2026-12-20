"""Parser tests: PDF, Excel (.xlsx), CSV, JSON and unsupported inputs."""
from __future__ import annotations

import io
import json
import pathlib

import pytest

from helpers import FIXTURES, base_payload, write_json, write_xlsx

from financial_statement_analyzer import (
    DocumentParseError,
    FinancialStatementAnalyzer,
    InputValidationError,
    UnsupportedDocumentError,
)
from financial_statement_analyzer.parsers.base import detect_file_format, read_document
from financial_statement_analyzer.parsers.csv_parser import parse_csv
from financial_statement_analyzer.parsers.excel_parser import parse_xlsx
from financial_statement_analyzer.parsers.json_parser import parse_json
from financial_statement_analyzer.parsers.pdf_parser import assess_text_layer, parse_pdf


# ---------------------------------------------------------------------------
# PDF parsing
# ---------------------------------------------------------------------------

def test_scanned_pdf_without_text_layer_is_rejected_as_ocr_required(tmp_path):
    pypdf = pytest.importorskip("pypdf")
    writer = pypdf.PdfWriter()
    writer.add_blank_page(width=612, height=792)
    buffer = io.BytesIO()
    writer.write(buffer)
    scanned = tmp_path / "scan.pdf"
    scanned.write_bytes(buffer.getvalue())

    with pytest.raises(UnsupportedDocumentError) as exc_info:
        parse_pdf(scanned)
    assert exc_info.value.code == "ocr_required"
    assert "OCR" in exc_info.value.message

    with pytest.raises(UnsupportedDocumentError) as exc_info:
        FinancialStatementAnalyzer().analyze(scanned)
    assert exc_info.value.code == "ocr_required"
    assert exc_info.value.to_dict()["code"] == "ocr_required"


def test_assess_text_layer_flags_image_only_documents():
    from financial_statement_analyzer.models import ParsedPage

    pages = [ParsedPage(number=1, text="", lines=[]), ParsedPage(number=2, text="  ", lines=[])]
    info = assess_text_layer(pages)
    assert info["reliable_text_layer"] is False
    text_pages = [ParsedPage(number=1, text="Consolidated Balance Sheets " * 10, lines=["x"])]
    assert assess_text_layer(text_pages)["reliable_text_layer"] is True


def test_corrupt_pdf_raises_parse_error(tmp_path):
    bad = tmp_path / "corrupt.pdf"
    bad.write_text("this is not a pdf", encoding="utf-8")
    with pytest.raises(DocumentParseError) as exc_info:
        parse_pdf(bad)
    assert exc_info.value.code == "pdf_read_error"


# ---------------------------------------------------------------------------
# Format dispatch and unsupported inputs
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "name, expected",
    [("a.pdf", "pdf"), ("a.XLSX", "xlsx"), ("a.xlsm", "xlsx"), ("a.csv", "csv"), ("a.tsv", "csv"), ("a.json", "json")],
)
def test_detect_file_format(name, expected):
    assert detect_file_format(name) == expected


def test_unsupported_formats_raise_structured_errors(tmp_path):
    with pytest.raises(UnsupportedDocumentError) as exc_info:
        detect_file_format("report.docx")
    assert exc_info.value.code == "unsupported_format"

    with pytest.raises(UnsupportedDocumentError) as exc_info:
        detect_file_format("legacy.xls")
    assert exc_info.value.code == "unsupported_format"
    assert "xlsx" in exc_info.value.hint.lower()


def test_missing_file_raises_parse_error(tmp_path):
    with pytest.raises(DocumentParseError) as exc_info:
        read_document(tmp_path / "missing.pdf")
    assert exc_info.value.code == "file_not_found"


# ---------------------------------------------------------------------------
# CSV
# ---------------------------------------------------------------------------

def test_csv_parser_reads_numbers_parentheses_dashes_and_blanks(tmp_path):
    path = tmp_path / "table.csv"
    path.write_text(
        "Item,2025,2024\n"
        'Revenue,"1,234",(56)\n'
        "Other income,—,\n"
        '"Quoted label with, comma",10,20\n',
        encoding="utf-8",
    )
    document = parse_csv(path)
    table = document.tables[0]
    assert table.name == "table"
    assert table.rows[1] == ["Revenue", 1234.0, -56.0]
    assert table.rows[2] == ["Other income", "—", None]
    assert table.rows[3] == ["Quoted label with, comma", 10.0, 20.0]


def test_csv_analysis_detects_statement_type_unit_and_periods(csv_files, analyzer):
    result = analyzer.analyze(csv_files["income"], company_name="Demo Co")
    statement = result["statements"]["income_statement"]
    assert statement["located"] is True
    assert statement["periods"] == ["FY2025", "FY2024"]
    assert statement["reporting_unit"] == "thousands"
    assert statement["unit_scale"] == 1000.0
    fields = statement["fields"]
    assert fields["revenue"]["values"] == {"FY2025": 1_000_000.0, "FY2024": 800_000.0}
    assert fields["cost_of_revenue"]["values"] == {"FY2025": 600_000.0, "FY2024": 500_000.0}
    # Per-share amounts are not multiplied by the reporting unit scale.
    assert fields["basic_eps"]["values"] == {"FY2025": 1.4, "FY2024": 0.8}
    assert fields["diluted_eps"]["values"] == {"FY2025": 1.35, "FY2024": 0.78}
    # Gross profit is not reported: derived from revenue - cost of revenue.
    assert fields["gross_profit"]["status"] == "derived"
    assert fields["gross_profit"]["values"] == {"FY2025": 400_000.0, "FY2024": 300_000.0}
    assert result["company"]["name"] == "Demo Co"
    assert any("currency" in warning.lower() for warning in result["warnings"])


def test_csv_semicolon_delimiter(tmp_path):
    path = tmp_path / "semi.csv"
    path.write_text("Item;2025;2024\nRevenue;100;90\n", encoding="utf-8")
    document = parse_csv(path)
    assert document.tables[0].rows[1] == ["Revenue", 100.0, 90.0]


# ---------------------------------------------------------------------------
# Excel
# ---------------------------------------------------------------------------

def _build_workbook(path: pathlib.Path) -> pathlib.Path:
    income_rows = [
        ["Income Statement"],
        ["USD (in thousands)"],
        ["Year Ended December 31,", None, None, None],
        [None, "Note", 2025, 2024],
        ["Revenue", 5, 1000, 800],
        ["Cost of sales", None, -600, -500],
        ["Selling, general and administrative expenses", None, -200, -180],
        ["Operating income", None, 200, 120],
        ["Interest expense", None, -20, -15],
        ["Income before income taxes", None, 180, 105],
        ["Income tax expense", None, -40, -25],
        ["Net income", None, 140, 80],
        ["Basic EPS", None, 1.40, 0.80],
    ]
    balance_rows = [
        ["Balance Sheet"],
        ["USD thousands"],
        ["As of December 31,", None, None, None],
        [None, "Note", 2025, 2024],
        ["Assets", None, None, None],
        ["Current assets", None, None, None],
        ["Cash and cash equivalents", None, 300, 250],
        ["Accounts receivable, net", None, 150, 120],
        ["Inventory", None, 100, 90],
        ["Total current assets", None, 550, 460],
        ["Total assets", None, 1000, 860],
        ["Current liabilities", None, None, None],
        ["Accounts payable", None, 120, 100],
        ["Total current liabilities", None, 170, 140],
        ["Long-term debt", None, 300, 250],
        ["Total liabilities", None, 470, 390],
        ["Total stockholders' equity", None, 530, 470],
    ]
    cash_rows = [
        ["Cash Flow Statement"],
        ["USD thousands"],
        ["Year Ended December 31,", None, None],
        [None, 2025, 2024],
        ["Net cash provided by operating activities", 180, 150],
        ["Net cash used in investing activities", -70, -60],
        ["Net cash used in financing activities", -40, -30],
        ["Purchases of property and equipment", -50, -45],
        ["Net increase in cash and cash equivalents", 70, 60],
        ["Cash and cash equivalents at beginning of year", 230, 170],
        ["Cash and cash equivalents at end of year", 300, 230],
    ]
    return write_xlsx(path, {"Income Statement": income_rows, "Balance Sheet": balance_rows, "Cash Flow Statement": cash_rows})


def test_xlsx_parser_reads_sheets_and_cells(tmp_path):
    path = _build_workbook(tmp_path / "model.xlsx")
    document = parse_xlsx(path)
    assert document.file_format == "xlsx"
    assert [table.name for table in document.tables] == ["Income Statement", "Balance Sheet", "Cash Flow Statement"]
    income = document.tables[0]
    assert income.rows[4] == ["Revenue", 5, 1000, 800]
    assert income.rows[1] == ["USD (in thousands)"]


def test_xlsx_analysis_end_to_end(tmp_path, analyzer):
    path = _build_workbook(tmp_path / "model.xlsx")
    result = analyzer.analyze(path, company_name="Workbook Co")
    assert result["document"]["file_format"] == "xlsx"
    assert result["document"]["sheet_names"] == ["Income Statement", "Balance Sheet", "Cash Flow Statement"]
    assert result["statements"]["income_statement"]["reporting_unit"] == "thousands"
    assert result["statements"]["income_statement"]["currency"] == "USD"
    assert result["statements"]["income_statement"]["source_sheets"] == ["Income Statement"]
    revenue = result["statements"]["income_statement"]["fields"]["revenue"]
    assert revenue["values"] == {"FY2025": 1_000_000.0, "FY2024": 800_000.0}
    assert revenue["provenance"]["FY2025"]["sources"][0]["sheet"] == "Income Statement"
    assert result["statements"]["balance_sheet"]["fields"]["total_assets"]["values"]["FY2025"] == 1_000_000.0
    assert result["statements"]["cash_flow"]["fields"]["operating_cash_flow"]["values"]["FY2025"] == 180_000.0
    assert result["validation"]["summary"]["fail"] == 0
    # Balance sheet identity passes because 1000 = 470 + 530 (scaled by 1000).
    statuses = {(c["check"], c.get("period")): c["status"] for c in result["validation"]["checks"]}
    assert statuses[("balance_sheet_identity", "FY2025")] == "pass"


def test_invalid_xlsx_raises_parse_error(tmp_path):
    bad = tmp_path / "bad.xlsx"
    bad.write_text("not a zip", encoding="utf-8")
    with pytest.raises(DocumentParseError) as exc_info:
        parse_xlsx(bad)
    assert exc_info.value.code == "xlsx_read_error"


# ---------------------------------------------------------------------------
# JSON
# ---------------------------------------------------------------------------

def test_json_row_based_analysis(tmp_path, analyzer):
    payload = {
        "statement": "income_statement",
        "company": "Json Co",
        "currency": "USD",
        "unit": "thousands",
        "periods": [2025, 2024],
        "rows": [
            {"label": "Revenue", "values": [1000, 800]},
            {"label": "Cost of sales", "values": [-600, -500]},
            {"label": "Research and development expenses", "values": [-100, -90]},
            {"label": "Selling, general and administrative expenses", "values": [-100, -80]},
            {"label": "Operating income", "values": [200, 130]},
            {"label": "Net income", "values": [140, 90]},
        ],
    }
    path = write_json(tmp_path, "income.json", payload)
    result = analyzer.analyze(path)
    income = result["statements"]["income_statement"]
    assert income["periods"] == ["FY2025", "FY2024"]
    assert income["reporting_unit"] == "thousands"
    assert income["fields"]["revenue"]["values"] == {"FY2025": 1_000_000.0, "FY2024": 800_000.0}
    assert income["fields"]["cost_of_revenue"]["values"] == {"FY2025": 600_000.0, "FY2024": 500_000.0}
    assert result["company"]["name"] == "Json Co"
    assert result["company"]["reporting_currency"] == "USD"


def test_json_multi_table_payload(tmp_path, analyzer):
    payload = {
        "tables": [
            {
                "statement": "income_statement", "currency": "USD", "unit": "units", "periods": [2025, 2024],
                "rows": [{"label": "Revenue", "values": [1000, 800]}, {"label": "Net income", "values": [140, 80]}],
            },
            {
                "statement": "balance_sheet", "currency": "USD", "unit": "units", "periods": [2025, 2024],
                "rows": [
                    {"label": "Total assets", "values": [1000, 860]},
                    {"label": "Total liabilities", "values": [470, 390]},
                    {"label": "Total equity", "values": [530, 470]},
                ],
            },
        ]
    }
    path = write_json(tmp_path, "multi.json", payload)
    result = analyzer.analyze(path, company_name="Multi Co")
    assert set(result["statements"]) == {"income_statement", "balance_sheet"}
    coverage = next(c for c in result["validation"]["checks"] if c["check"] == "statement_coverage")
    assert coverage["status"] == "warning"
    assert "cash_flow" in coverage["missing_statements"]


def test_json_normalized_payload_runs_analysis(tmp_path, analyzer):
    path = write_json(tmp_path, "normalized.json", base_payload())
    result = analyzer.analyze(path)
    assert result["statements"]["income_statement"]["fields"]["revenue"]["values"]["FY2025"] == 1000.0
    assert result["ratios"]["FY2025"]["profitability"]["gross_margin"]["value"] == pytest.approx(0.4)
    assert result["validation"]["summary"]["fail"] == 0
    assert any("pre-normalized" in item for item in result["limitations"])


def test_json_invalid_structures_raise_input_validation(tmp_path):
    path = write_json(tmp_path, "bad.json", {"hello": "world"})
    with pytest.raises(InputValidationError) as exc_info:
        parse_json(path)
    assert exc_info.value.code == "invalid_json_input"

    path2 = write_json(tmp_path, "bad_rows.json", {"statement": "income_statement", "rows": "not-a-list"})
    with pytest.raises(InputValidationError):
        parse_json(path2)

    path3 = tmp_path / "broken.json"
    path3.write_text("{not json", encoding="utf-8")
    with pytest.raises(DocumentParseError):
        parse_json(path3)


def test_json_unknown_statement_type_rejected(tmp_path):
    path = write_json(tmp_path, "unknown.json", {"statement": "cash_floww", "rows": [["Revenue", 1, 2]]})
    with pytest.raises(InputValidationError):
        parse_json(path)


def test_chinese_cas_csv_end_to_end(tmp_path, analyzer):
    path = tmp_path / "利润表.csv"
    path.write_text(
        "利润表,,\n"
        "单位：千元,,\n"
        "项目,2025年度,2024年度\n"
        "营业收入,1000,800\n"
        "营业成本,600,500\n"
        "销售费用,100,90\n"
        "管理费用,80,70\n"
        "营业利润,220,140\n"
        "财务费用,20,15\n"
        "利润总额,200,125\n"
        "所得税费用,40,25\n"
        "净利润,160,100\n"
        "归属于母公司所有者的净利润,160,100\n"
        "基本每股收益,1.60,1.00\n",
        encoding="utf-8",
    )
    result = analyzer.analyze(path, company_name="示例公司", currency="CNY")
    statement = result["statements"]["income_statement"]
    assert statement["reporting_unit"] == "thousands"
    assert statement["currency"] == "CNY"
    fields = statement["fields"]
    assert fields["revenue"]["values"] == {"FY2025": 1_000_000.0, "FY2024": 800_000.0}
    assert fields["cost_of_revenue"]["values"] == {"FY2025": 600_000.0, "FY2024": 500_000.0}
    assert fields["operating_income"]["values"] == {"FY2025": 220_000.0, "FY2024": 140_000.0}
    assert fields["interest_expense"]["values"] == {"FY2025": 20_000.0, "FY2024": 15_000.0}
    assert fields["income_before_tax"]["values"] == {"FY2025": 200_000.0, "FY2024": 125_000.0}
    assert fields["income_tax_expense"]["values"] == {"FY2025": 40_000.0, "FY2024": 25_000.0}
    assert fields["net_income"]["values"] == {"FY2025": 160_000.0, "FY2024": 100_000.0}
    assert fields["profit_attributable_to_owners"]["values"] == {"FY2025": 160_000.0, "FY2024": 100_000.0}
    assert fields["basic_eps"]["values"] == {"FY2025": 1.6, "FY2024": 1.0}
    assert fields["gross_profit"]["values"] == {"FY2025": 400_000.0, "FY2024": 300_000.0}
    assert result["company"]["name"] == "示例公司"
    assert result["company"]["reporting_currency"] == "CNY"


def test_document_without_recognizable_statements_returns_clear_error(tmp_path, analyzer):
    path = tmp_path / "notes.csv"
    path.write_text("Item,2025,2024\nSome random table,1,2\nAnother line,3,4\n", encoding="utf-8")
    with pytest.raises(Exception) as exc_info:
        analyzer.analyze(path)
    assert getattr(exc_info.value, "code", None) == "no_statements_found"


# ---------------------------------------------------------------------------
# Regression tests for audit remediation (PDF robustness, scope, names)
# ---------------------------------------------------------------------------

def _synthetic_document(pages_lines: list[list[str]]):
    from financial_statement_analyzer.models import ParsedDocument, ParsedPage

    pages = [
        ParsedPage(number=index, text="\n".join(lines), lines=list(lines))
        for index, lines in enumerate(pages_lines, start=1)
    ]
    return ParsedDocument(
        source_path=None, file_name="synthetic.pdf", file_format="pdf", pages=pages, text_available=True,
    )


def _statement_page_lines(title: str, rows: int = 4) -> list[str]:
    lines = [title, "2025 2024"]
    lines.extend(f"Line item {index} {100 + index} {90 + index}" for index in range(rows))
    return lines


def test_pdf_continuation_supports_more_than_four_pages_and_warns_when_truncated():
    from financial_statement_analyzer.parsers.statement_extractor import locate_pdf_statements

    continuation = [f"Balance row {index} {index} {index - 1}" for index in range(3)]
    pages = [_statement_page_lines("Consolidated Balance Sheets", rows=4)] + [continuation for _ in range(6)]
    locations, warnings = locate_pdf_statements(_synthetic_document(pages))
    assert locations["balance_sheet"].pages == list(range(1, 8))
    assert not any("may continue beyond" in warning for warning in warnings)

    long_pages = [_statement_page_lines("Consolidated Balance Sheets", rows=4)] + [continuation for _ in range(14)]
    locations_long, warnings_long = locate_pdf_statements(_synthetic_document(long_pages))
    # One confirmed page plus the 12-page continuation limit.
    assert locations_long["balance_sheet"].pages == list(range(1, 14))
    assert any("may continue beyond page 13" in warning and "Review the statement manually" in warning
               for warning in warnings_long)


def test_statement_scope_detection_and_consolidated_preference():
    from financial_statement_analyzer.parsers.statement_extractor import (
        detect_statement_scope,
        locate_pdf_statements,
    )

    assert detect_statement_scope("Consolidated Balance Sheets") == "consolidated"
    assert detect_statement_scope("合併資產負債表") == "consolidated"
    assert detect_statement_scope("Parent Company Balance Sheet") == "parent_company"
    assert detect_statement_scope("本公司資產負債表") == "parent_company"
    assert detect_statement_scope("Balance Sheet") == "unspecified"

    parent_lines = ["Parent Company", "Balance Sheet", "2025 2024"] + [
        f"Line {i} {100 + i} {90 + i}" for i in range(4)
    ]
    consolidated_lines = _statement_page_lines("Consolidated Balance Sheets", rows=4)
    locations, warnings = locate_pdf_statements(_synthetic_document([parent_lines, [""], consolidated_lines]))
    chosen = locations["balance_sheet"]
    assert chosen.pages == [3]
    assert chosen.scope == "consolidated"
    assert any("pages [1]" in warning and "ignored" in warning for warning in warnings)

    lone_locations, lone_warnings = locate_pdf_statements(
        _synthetic_document([_statement_page_lines("Balance Sheet", rows=4)])
    )
    assert lone_locations["balance_sheet"].scope == "unspecified"
    assert any("not explicitly marked as consolidated" in warning for warning in lone_warnings)


def test_tabular_input_prefers_consolidated_statement_when_duplicate_type_exists(tmp_path, analyzer):
    payload = {
        "tables": [
            {
                "statement": "balance_sheet", "name": "Parent Company Balance Sheet",
                "currency": "USD", "unit": "units", "periods": [2025, 2024],
                "rows": [
                    ["Total assets", "100", "90"],
                    ["Total liabilities", "50", "40"],
                    ["Total equity", "50", "50"],
                ],
            },
            {
                "statement": "balance_sheet", "name": "Consolidated Balance Sheet",
                "currency": "USD", "unit": "units", "periods": [2025, 2024],
                "rows": [
                    ["Total assets", "200", "190"],
                    ["Total liabilities", "100", "90"],
                    ["Total equity", "100", "100"],
                ],
            },
        ]
    }
    path = write_json(tmp_path, "duplicate_statements.json", payload)
    result = analyzer.analyze(path)
    statement = result["statements"]["balance_sheet"]
    assert statement["scope"] == "consolidated"
    assert statement["fields"]["total_assets"]["values"]["FY2025"] == 200.0
    assert any("replaces earlier unqualified table" in warning for warning in result["warnings"])
    assert any("Additional" not in warning and "not explicitly marked as consolidated" not in warning
               for warning in result["warnings"])


def test_chinese_company_name_detection():
    from financial_statement_analyzer.parsers.statement_extractor import detect_company_name

    doc = _synthetic_document([
        ["騰訊控股有限公司", "合併資產負債表", "2025 2024"],
        ["貴州茅台酒股份有限公司", "利潤表"],
    ])
    assert detect_company_name(doc) == "騰訊控股有限公司"


def test_currency_override_conflict_on_parsed_csv_is_rejected(tmp_path, analyzer):
    path = tmp_path / "usd_statement.csv"
    path.write_text(
        "Income Statement\nUSD (in thousands)\nYear Ended December 31,\nItem,2025,2024\nRevenue,1000,900\nNet income,100,90\n",
        encoding="utf-8",
    )
    with pytest.raises(InputValidationError) as exc_info:
        analyzer.analyze(path, currency="HKD")
    assert exc_info.value.code == "currency_override_conflict"
    assert "no foreign-exchange conversion" in exc_info.value.message.lower()

    result = analyzer.analyze(path, currency="USD")
    assert result["company"]["reporting_currency"] == "USD"
    assert result["statements"]["income_statement"]["currency"] == "USD"
