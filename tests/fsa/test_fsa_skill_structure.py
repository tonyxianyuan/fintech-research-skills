"""Skill structure, documentation and dependency-isolation tests."""
from __future__ import annotations

import ast
import sys

import pytest

from helpers import ROOT

SKILL_DIR = ROOT / "skills" / "financial-statement-analyzer"
SKILL_MD = SKILL_DIR / "SKILL.md"
REFERENCE_FILES = (
    "financial_schema.md",
    "accounting_conventions.md",
    "field_mappings.md",
    "analysis_methods.md",
    "output_format.md",
)


def _frontmatter(text: str) -> dict[str, str]:
    assert text.startswith("---\n"), "SKILL.md must start with YAML frontmatter"
    end = text.find("\n---\n", 4)
    assert end != -1, "SKILL.md frontmatter is not closed"
    data: dict[str, str] = {}
    current = None
    for line in text[4:end].splitlines():
        if line.startswith(" ") and current:
            data[current] += " " + line.strip()
        elif ":" in line:
            key, value = line.split(":", 1)
            current = key.strip()
            data[current] = value.strip()
    return data


def test_delivered_files_exist():
    expected = [
        SKILL_MD,
        SKILL_DIR / "agents" / "ui_metadata.yaml",
        SKILL_DIR / "scripts" / "analyze.py",
        SKILL_DIR / "assets" / "report_template.md",
        *(SKILL_DIR / "references" / name for name in REFERENCE_FILES),
        *(SKILL_DIR / "scripts" / "financial_statement_analyzer").glob("*.py"),
        *(SKILL_DIR / "scripts" / "financial_statement_analyzer" / "parsers").glob("*.py"),
        *(SKILL_DIR / "scripts" / "financial_statement_analyzer" / "adapters").glob("*.py"),
        *(SKILL_DIR / "scripts" / "financial_statement_analyzer" / "normalization").glob("*.py"),
        *(SKILL_DIR / "scripts" / "financial_statement_analyzer" / "analysis").glob("*.py"),
    ]
    for path in expected:
        assert path.is_file(), f"missing deliverable: {path.relative_to(ROOT)}"


def test_skill_md_frontmatter_and_sections():
    text = SKILL_MD.read_text(encoding="utf-8")
    meta = _frontmatter(text)
    assert meta["name"] == "financial-statement-analyzer"
    assert len(meta["description"]) > 120
    assert "Use when" in meta["description"]
    for heading in (
        "## What this skill does",
        "## When to use this skill",
        "## Workflow",
        "## Running the analyzer",
        "## Input formats",
        "## Output contract",
        "## Validation and data provenance",
        "## Accounting standards",
        "## References",
        "## Limitations",
    ):
        assert heading in text, f"missing heading: {heading}"
    for name in REFERENCE_FILES:
        assert f"references/{name}" in text
    assert "scripts/analyze.py" in text
    assert "scripts/financial_statement_analyzer/" in text
    assert "assets/report_template.md" in text


def test_ui_metadata():
    text = (SKILL_DIR / "agents" / "ui_metadata.yaml").read_text(encoding="utf-8")
    assert "name:" in text
    assert "Financial Statement Analyzer" in text
    assert "description:" in text


@pytest.mark.parametrize("name", REFERENCE_FILES)
def test_reference_documents_have_substance(name):
    text = (SKILL_DIR / "references" / name).read_text(encoding="utf-8")
    assert len(text) > 800, f"{name} is too short to document conventions"
    assert text.startswith("# ")


def test_documentation_covers_required_conventions():
    schema = (SKILL_DIR / "references" / "financial_schema.md").read_text(encoding="utf-8")
    for token in ("provenance", "status", "unit_scale", "extracted", "derived", "unavailable", "raw_value", "mapping_method"):
        assert token in schema
    conventions = (SKILL_DIR / "references" / "accounting_conventions.md").read_text(encoding="utf-8")
    for token in ("US GAAP", "HKFRS", "IFRS", "CAS", "current liabilities", "per share", "dash"):
        assert token in conventions
    mappings = (SKILL_DIR / "references" / "field_mappings.md").read_text(encoding="utf-8")
    for token in ("Revenue", "营业收入", "營業收入", "資產總值", "經營活動所得現金淨額", "Net Income", "Profit for the year", "Profit Attributable to Owners"):
        assert token in mappings
    methods = (SKILL_DIR / "references" / "analysis_methods.md").read_text(encoding="utf-8")
    for token in ("Gross margin", "Quick ratio", "Free cash flow", "DuPont", "CAGR", "percentage point", "negative base", "Cash conversion"):
        assert token in methods
    output = (SKILL_DIR / "references" / "output_format.md").read_text(encoding="utf-8")
    for token in (
        "Company Overview", "Financial Data Summary", "Profitability Analysis", "Liquidity Analysis",
        "Solvency and Leverage Analysis", "Cash Flow Analysis", "Historical Trend Analysis",
        "Key Financial Strengths", "Potential Financial Risks", "Data Limitations and Sources",
    ):
        assert token in output


def test_report_template_lists_ten_sections():
    template = (SKILL_DIR / "assets" / "report_template.md").read_text(encoding="utf-8")
    for index, title in enumerate(
        (
            "Company Overview", "Financial Data Summary", "Profitability Analysis", "Liquidity Analysis",
            "Solvency and Leverage Analysis", "Cash Flow Analysis", "Historical Trend Analysis",
            "Key Financial Strengths", "Potential Financial Risks", "Data Limitations and Sources",
        ),
        start=1,
    ):
        assert title in template
        assert str(index) in template


def test_registry_capabilities_metadata():
    from financial_statement_analyzer import describe_fields, get_capabilities, list_ratios
    from financial_statement_analyzer.normalization.field_mapping import FIELD_SPECS

    capabilities = get_capabilities()
    assert capabilities["input_formats"] == ["pdf", "xlsx", "csv", "json"]
    assert set(capabilities["accounting_standards"]) == {"US GAAP", "HKFRS", "IFRS", "CAS"}
    assert capabilities["statements"] == ["income_statement", "balance_sheet", "cash_flow"]
    assert capabilities["field_count"] == len(FIELD_SPECS) + 1
    assert set(capabilities["adapters"]) == {"us_gaap", "hkfrs_ifrs", "cas", "generic"}
    assert capabilities["ratios"]["profitability"] == [
        "gross_margin", "operating_margin", "net_margin", "roa", "roe", "dupont",
    ]
    names = {field["name"] for field in describe_fields()}
    for name in (
        "revenue", "cost_of_revenue", "gross_profit", "operating_income", "net_income", "profit_attributable_to_owners",
        "basic_eps", "diluted_eps", "cash_and_cash_equivalents", "total_assets", "total_liabilities", "total_equity",
        "total_debt", "short_term_debt", "long_term_debt", "operating_cash_flow", "capital_expenditure",
        "dividends_paid", "share_repurchases", "free_cash_flow",
    ):
        assert name in names, f"missing canonical field {name}"
    assert {item["name"] for item in list_ratios("liquidity")} == {"current_ratio", "quick_ratio", "cash_ratio"}
    assert {item["name"] for item in list_ratios("efficiency")} == {
        "asset_turnover", "receivables_turnover", "inventory_turnover",
    }
    for field in describe_fields("income_statement"):
        assert field["statement"] == "income_statement"
        assert field["label"] and field["description"]


def test_runtime_package_has_no_llm_or_heavy_third_party_imports():
    package_dir = SKILL_DIR / "scripts" / "financial_statement_analyzer"
    allowed_third_party = {"pypdf", "financial_calculator"}
    stdlib = set(sys.stdlib_module_names)
    imported: set[str] = set()
    for path in package_dir.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom):
                if node.level == 0 and node.module:
                    imported.add(node.module.split(".")[0])
    forbidden = {
        "openai", "anthropic", "langchain", "llama_index", "google", "cohere", "requests", "httpx",
        "pandas", "numpy", "openpyxl", "pdfplumber", "fitz", "tensorflow", "torch",
    }
    found_forbidden = imported & forbidden
    assert not found_forbidden, f"unexpected runtime dependency/LLM import: {found_forbidden}"
    # Only declared optional dependency for PDF parsing is allowed beyond stdlib and the package itself.
    third_party = {
        name for name in imported
        if name not in stdlib and name != "financial_statement_analyzer" and not name.startswith("_")
    }
    assert third_party <= allowed_third_party, f"unexpected third-party imports: {third_party}"


def test_readme_describes_phase_two_skill():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "financial-statement-analyzer" in readme
    assert "Financial Statement Analyzer" in readme
    assert "golden" in readme.lower() or "tests/fsa" in readme
    # README must remain ASCII-only (repository convention).
    readme.encode("ascii")
