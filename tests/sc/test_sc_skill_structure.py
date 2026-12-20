"""Structural validation of the Stock Comparison Skill, docs and offline constraints."""
from __future__ import annotations

import ast
import json
import pathlib
import sys

import pytest

from sc_helpers import EXAMPLES, ROOT

from stock_comparison import describe_metric, get_capabilities, list_metrics
from stock_comparison.registry import (
    FUNDAMENTAL_CATEGORIES,
    FUNDAMENTAL_ORDER,
    HISTORICAL_ORDER,
    METRIC_CATALOG,
    RISK_ORDER,
    VALUATION_ORDER,
)

SKILL_DIR = ROOT / "skills" / "stock-comparison"
PACKAGE_DIR = SKILL_DIR / "scripts" / "stock_comparison"
SKILL_MD = SKILL_DIR / "SKILL.md"
REFERENCE_FILES = ("data_schema.md", "valuation_conventions.md", "comparison_methods.md", "data_usage.md")
EXPECTED_MODULES = (
    "__init__.py",
    "core.py",
    "models.py",
    "registry.py",
    "data_loader.py",
    "validator.py",
    "adapters/__init__.py",
    "adapters/financial_adapter.py",
    "adapters/calculator_adapter.py",
    "analysis/__init__.py",
    "analysis/fundamentals.py",
    "analysis/valuation.py",
    "analysis/performance.py",
    "analysis/risk.py",
    "analysis/comparison.py",
    "analysis/report_builder.py",
    "normalization/__init__.py",
    "normalization/ticker.py",
    "normalization/currency.py",
    "normalization/periods.py",
)
DOC_FILES = [
    SKILL_MD,
    SKILL_DIR / "agents" / "ui_metadata.yaml",
    SKILL_DIR / "assets" / "comparison_report_template.md",
    *(SKILL_DIR / "references" / name for name in REFERENCE_FILES),
]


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


def test_expected_structure_exists():
    expected = [
        SKILL_MD,
        SKILL_DIR / "agents" / "ui_metadata.yaml",
        SKILL_DIR / "assets" / "comparison_report_template.md",
        SKILL_DIR / "scripts" / "compare.py",
        *(SKILL_DIR / "references" / name for name in REFERENCE_FILES),
        *(PACKAGE_DIR / relative for relative in EXPECTED_MODULES),
    ]
    for path in expected:
        assert path.is_file(), f"missing deliverable: {path.relative_to(ROOT)}"


def test_skill_md_frontmatter_and_sections():
    text = SKILL_MD.read_text(encoding="utf-8")
    meta = _frontmatter(text)
    assert set(meta) == {"name", "description"}
    assert meta["name"] == "stock-comparison"
    assert len(meta["description"]) > 200
    assert "Use when" in meta["description"]
    for heading in (
        "## What this skill does",
        "## When to use this skill",
        "## Workflow",
        "## Input data",
        "## Comparison modes",
        "## Running the comparison",
        "## Output contract",
        "## Valuation, currency and FX conventions",
        "## Historical performance and risk conventions",
        "## Data quality, provenance and licensing",
        "## References",
        "## Limitations",
    ):
        assert heading in text, f"missing heading: {heading}"
    for name in REFERENCE_FILES:
        assert f"references/{name}" in text
    assert "scripts/compare.py" in text
    assert "scripts/stock_comparison/" in text
    assert "assets/comparison_report_template.md" in text
    assert "historical_performance" in text
    assert "fundamentals" in text
    assert "not investment advice" in text


def test_ui_metadata():
    text = (SKILL_DIR / "agents" / "ui_metadata.yaml").read_text(encoding="utf-8")
    assert "name:" in text
    assert "Stock Comparison" in text
    assert "description:" in text


@pytest.mark.parametrize("name", REFERENCE_FILES)
def test_reference_documents_have_substance(name):
    text = (SKILL_DIR / "references" / name).read_text(encoding="utf-8")
    assert len(text) > 2500, f"{name} is too short to document conventions"
    assert text.startswith("# ")


def test_reference_content_covers_required_conventions():
    schema = (SKILL_DIR / "references" / "data_schema.md").read_text(encoding="utf-8")
    for token in (
        "ticker", "observation_date", "shares_outstanding", "forward_eps", "source_currency",
        "target_currency", "rate_date", "license_name", "redistribution_allowed",
        "invalid_input", "not_comparable", "incomplete", "comparison_values", "CSV", "XLSX",
    ):
        assert token in schema, f"data_schema.md missing {token}"
    valuation = (SKILL_DIR / "references" / "valuation_conventions.md").read_text(encoding="utf-8")
    for token in (
        "Market capitalization", "Trailing P/E", "Forward P/E", "Earnings yield", "P/B",
        "P/S", "Enterprise value", "EV/EBITDA", "1 source = rate target", "incomplete",
    ):
        assert token in valuation, f"valuation_conventions.md missing {token}"
    methods = (SKILL_DIR / "references" / "comparison_methods.md").read_text(encoding="utf-8")
    for token in (
        "gross_margin", "current_ratio", "debt_to_equity", "free_cash_flow", "asset_turnover",
        "252", "365.25", "Maximum drawdown", "Sharpe ratio", "Correlation", "Beta",
        "accounting standard", "Materiality",
    ):
        assert token in methods, f"comparison_methods.md missing {token}"
    usage = (SKILL_DIR / "references" / "data_usage.md").read_text(encoding="utf-8")
    for token in (
        "offline", "No market data APIs", "licensing metadata", "redistribution", "synthetic",
        "user", "responsib",
    ):
        assert token.lower() in usage.lower(), f"data_usage.md missing {token}"


def test_report_template_lists_twelve_sections():
    template = (SKILL_DIR / "assets" / "comparison_report_template.md").read_text(encoding="utf-8")
    titles = (
        "Executive Summary", "Company Overview", "Financial Performance Comparison",
        "Profitability Comparison", "Liquidity and Leverage Comparison", "Cash Flow Comparison",
        "Valuation Comparison", "Historical Stock Performance", "Risk Comparison",
        "Key Differences", "Data Quality and Limitations", "Sources and Methodology",
    )
    for index, title in enumerate(titles, start=1):
        assert f"## {index}. {title}" in template


def test_delivered_docs_are_ascii_english():
    for path in DOC_FILES:
        try:
            path.read_text(encoding="ascii")
        except UnicodeDecodeError as exc:  # pragma: no cover - failure path
            pytest.fail(f"{path.relative_to(ROOT)} contains non-ASCII characters: {exc}")


def test_runtime_package_has_no_network_or_heavy_dependencies():
    allowed = {
        "__future__", "copy", "csv", "datetime", "io", "json", "math", "pathlib", "re", "sys",
        "tempfile", "typing", "financial_calculator", "financial_statement_analyzer",
    }
    forbidden = {
        "socket", "http", "urllib", "requests", "httpx", "aiohttp", "ftplib", "ssl",
        "yfinance", "pandas", "numpy", "openai", "anthropic", "langchain", "scipy",
    }
    imported: set[str] = set()
    for path in PACKAGE_DIR.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                imported.add(node.module.split(".")[0])
    assert not (imported & forbidden), f"forbidden imports: {imported & forbidden}"
    non_stdlib = {name for name in imported if name not in sys.stdlib_module_names and name not in ("financial_calculator", "financial_statement_analyzer")}
    assert non_stdlib == set(), f"unexpected third-party imports: {non_stdlib}"
    unexpected = imported - allowed
    assert unexpected == set(), f"unexpected imports: {unexpected}"


def test_no_scraping_or_data_api_strings_in_runtime_code():
    code = "\n".join(
        path.read_text(encoding="utf-8") for path in PACKAGE_DIR.rglob("*.py")
    ).lower()
    for token in ("yfinance", "alpha vantage", "alphavantage", "financialmodelingprep", "api_key", "scrape", "urlopen"):
        assert token not in code, f"runtime code contains forbidden token: {token}"


def test_registry_capabilities_and_metric_catalog():
    capabilities = get_capabilities()
    assert capabilities["name"] == "stock-comparison"
    assert capabilities["offline_only"] is True
    assert capabilities["network_access"] is False
    assert capabilities["automatic_data_retrieval"] is False
    assert capabilities["input_formats"] == ["csv", "xlsx", "json", "pdf", "fsa_result", "python_objects"]
    assert capabilities["modes"] == ["auto", "fundamentals", "historical_performance"]
    assert capabilities["markets"] == ["US", "HK"]
    assert capabilities["currencies"] == ["USD", "HKD", "CNY"]
    assert capabilities["statuses"] == ["computed", "skipped", "incomplete", "not_comparable", "invalid_input"]
    assert capabilities["metric_groups"]["fundamental"] == list(FUNDAMENTAL_ORDER)
    assert capabilities["metric_groups"]["valuation"] == list(VALUATION_ORDER)
    assert capabilities["metric_groups"]["historical"] == list(HISTORICAL_ORDER)
    assert capabilities["metric_groups"]["risk"] == list(RISK_ORDER)
    assert dict(FUNDAMENTAL_CATEGORIES)["profitability"] == (
        "revenue", "revenue_growth", "gross_margin", "operating_margin", "net_margin", "roa", "roe",
    )
    assert set(FUNDAMENTAL_ORDER) | set(VALUATION_ORDER) | set(HISTORICAL_ORDER) | set(RISK_ORDER) == set(METRIC_CATALOG)
    assert len(list_metrics()) == len(METRIC_CATALOG)
    for spec in list_metrics():
        assert {"name", "label", "group", "category", "display", "unit", "description", "method", "interpretation_prompt"} <= set(spec)
        assert spec["description"] and spec["interpretation_prompt"]
        json.dumps(spec)
    assert describe_metric("pe_ratio")["display"] == "multiple"
    with pytest.raises(KeyError):
        describe_metric("not_a_metric")
    for name in capabilities["integrations"]["financial_calculator"]:
        assert any(spec["name"] == name for spec in list_metrics())


def test_examples_are_present_and_synthetic():
    expected = (
        "comparison_config.json", "snapshots.csv", "aaa_financials.json", "hk0700_financials.json",
        "aaa_prices.csv", "hk0700_prices.csv", "aaa_benchmark_prices.csv",
    )
    for name in expected:
        assert (EXAMPLES / name).is_file(), name
    config = json.loads((EXAMPLES / "comparison_config.json").read_text(encoding="utf-8"))
    assert config["companies"] == ["AAA", "0700.HK"]
    assert config["comparison_currency"] == "USD"
    assert "synthetic" in json.dumps(config).lower()
    for name in ("aaa_prices.csv", "hk0700_prices.csv", "snapshots.csv", "aaa_benchmark_prices.csv"):
        assert "synthetic" in (EXAMPLES / name).read_text(encoding="utf-8").lower()
