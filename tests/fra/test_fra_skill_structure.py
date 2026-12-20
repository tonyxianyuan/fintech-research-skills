"""Structural validation of the Financial Research Assistant Skill and docs."""
from __future__ import annotations

import ast
import json
import pathlib
import sys

import pytest

from fra_helpers import EXAMPLES, ROOT

from financial_research_assistant import (
    CAPABILITIES,
    TASK_DEFINITIONS,
    FinancialResearchAssistant,
    get_capabilities,
    get_capability,
    get_handler,
    get_task_definition,
    list_capabilities,
    register_handler,
)

SKILL_DIR = ROOT / "skills" / "financial-research-assistant"
PACKAGE_DIR = SKILL_DIR / "scripts" / "financial_research_assistant"
SKILL_MD = SKILL_DIR / "SKILL.md"
REFERENCE_FILES = (
    "task_types.md",
    "research_schema.md",
    "orchestration.md",
    "evidence_rules.md",
    "reporting_guidelines.md",
)
EXPECTED_MODULES = (
    "__init__.py",
    "core.py",
    "models.py",
    "registry.py",
    "planner.py",
    "executor.py",
    "validator.py",
    "evidence.py",
    "report_builder.py",
    "adapters/__init__.py",
    "adapters/calculator_adapter.py",
    "adapters/statement_adapter.py",
    "adapters/comparison_adapter.py",
)
DOC_FILES = [
    SKILL_MD,
    SKILL_DIR / "agents" / "ui_metadata.yaml",
    SKILL_DIR / "assets" / "research_report_template.md",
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
        SKILL_DIR / "assets" / "research_report_template.md",
        SKILL_DIR / "scripts" / "research.py",
        *(SKILL_DIR / "references" / name for name in REFERENCE_FILES),
        *(PACKAGE_DIR / relative for relative in EXPECTED_MODULES),
    ]
    for path in expected:
        assert path.is_file(), f"missing deliverable: {path.relative_to(ROOT)}"


def test_skill_md_frontmatter_and_sections():
    text = SKILL_MD.read_text(encoding="utf-8")
    meta = _frontmatter(text)
    assert set(meta) == {"name", "description"}
    assert meta["name"] == "financial-research-assistant"
    assert len(meta["description"]) > 400
    assert "Use when" in meta["description"]
    assert "Never retrieves market data" in meta["description"]
    for heading in (
        "## What this skill does",
        "## When to use this skill",
        "## Workflow",
        "## Task types and required inputs",
        "## Running the assistant",
        "## Research plan and result contract",
        "## Evidence, validation and provenance",
        "## Reporting guidelines for the host LLM",
        "## Output contract",
        "## References",
        "## Limitations",
    ):
        assert heading in text, f"missing heading: {heading}"
    for name in REFERENCE_FILES:
        assert f"references/{name}" in text
    for token in (
        "scripts/research.py",
        "scripts/financial_research_assistant/",
        "assets/research_report_template.md",
        "financial_calculation",
        "company_analysis",
        "company_comparison",
        "historical_performance",
        "comprehensive_research",
        "needs_input",
        "partial",
        "not investment advice",
        "hypothesis",
    ):
        assert token in text, f"SKILL.md missing token: {token}"


def test_ui_metadata():
    text = (SKILL_DIR / "agents" / "ui_metadata.yaml").read_text(encoding="utf-8")
    assert "name:" in text
    assert "Financial Research Assistant" in text
    assert "description:" in text


@pytest.mark.parametrize("name", REFERENCE_FILES)
def test_reference_documents_have_substance(name):
    text = (SKILL_DIR / "references" / name).read_text(encoding="utf-8")
    assert len(text) > 2500, f"{name} is too short"
    assert text.startswith("# ")


def test_reference_content_covers_required_conventions():
    task_types = (SKILL_DIR / "references" / "task_types.md").read_text(encoding="utf-8")
    for token in (
        "financial_calculation", "company_analysis", "company_comparison",
        "historical_performance", "comprehensive_research", "calculate_financial_metric",
        "analyze_financial_statements", "compare_companies",
        "analyze_historical_performance", "needs_input", "partial", "market_data",
    ):
        assert token in task_types, f"task_types.md missing {token}"

    schema = (SKILL_DIR / "references" / "research_schema.md").read_text(encoding="utf-8")
    for token in (
        "research plan", "Research Result", "evidence_id", "finding_id", "EV001",
        "verification", "path_outside_base_dir", "provisional_value", "hypothesis",
        "licensing", "missing_inputs", "not_comparable", "invalid_input",
    ):
        assert token.lower() in schema.lower(), f"research_schema.md missing {token}"

    orchestration = (SKILL_DIR / "references" / "orchestration.md").read_text(encoding="utf-8")
    for token in (
        "Planner", "Executor", "Validator", "Evidence Registry", "Report Builder",
        "deterministic", "base_dir", "register_capability", "compare_companies",
        "analyze_historical_performance", "get_capabilities",
    ):
        assert token in orchestration, f"orchestration.md missing {token}"

    evidence = (SKILL_DIR / "references" / "evidence_rules.md").read_text(encoding="utf-8")
    for token in (
        "EV001", "F001", "computed", "skipped", "incomplete", "not_comparable",
        "invalid_input", "provenance", "verify_result", "licensing", "redistribution",
        "hypothesis", "provisional_value",
    ):
        assert token in evidence, f"evidence_rules.md missing {token}"

    reporting = (SKILL_DIR / "references" / "reporting_guidelines.md").read_text(encoding="utf-8")
    for token in (
        "Reported facts", "Deterministic calculations", "hypotheses",
        "buy, sell or hold", "buy, sell or hold recommendation",
        "Executive Summary", "Research Scope and Methodology", "Data Quality and Limitations",
        "Sources and Methodology", "not investment advice", "Unverified hypotheses",
    ):
        assert token.lower() in reporting.lower(), f"reporting_guidelines.md missing {token}"


def test_report_template_lists_fifteen_sections():
    template = (SKILL_DIR / "assets" / "research_report_template.md").read_text(encoding="utf-8")
    titles = (
        "Executive Summary", "Research Scope and Methodology", "Company Overview",
        "Financial Performance", "Profitability Analysis",
        "Liquidity and Leverage Comparison", "Cash Flow Analysis", "Valuation Analysis",
        "Historical Market Performance", "Comparative Analysis",
        "Relative Financial Advantages", "Relative Financial Risks",
        "Research Conclusion", "Data Quality and Limitations", "Sources and Methodology",
    )
    for index, title in enumerate(titles, start=1):
        assert f"## {index}. {title}" in template


def test_delivered_docs_and_examples_are_ascii_english():
    for path in DOC_FILES:
        try:
            path.read_text(encoding="utf-8").encode("ascii")
        except UnicodeEncodeError as exc:  # pragma: no cover - failure path
            pytest.fail(f"{path.relative_to(ROOT)} contains non-ASCII characters: {exc}")
    for path in EXAMPLES.rglob("*"):
        if path.is_file() and path.suffix in (".json", ".csv", ".md"):
            text = path.read_text(encoding="utf-8")
            text.encode("ascii")


def test_registry_capabilities_metadata_and_handlers():
    capabilities = get_capabilities()
    assert capabilities["name"] == "financial-research-assistant"
    assert capabilities["offline_only"] is True
    assert capabilities["network_access"] is False
    assert capabilities["llm_required"] is False
    assert capabilities["automatic_data_retrieval"] is False
    assert capabilities["task_types"] == [
        "financial_calculation", "company_analysis", "company_comparison",
        "historical_performance", "comprehensive_research",
    ]
    assert set(capabilities["capabilities"][0]) >= {
        "name", "title", "description", "skill", "required_inputs", "optional_inputs",
        "outputs", "dependencies", "validation", "task_types",
    }
    assert {item["name"] for item in capabilities["capabilities"]} == {
        "calculate_financial_metric", "analyze_financial_statements", "compare_companies",
        "analyze_historical_performance", "generate_research_report",
    }
    assert capabilities["handler_capabilities"] == sorted([
        "calculate_financial_metric", "analyze_financial_statements",
        "compare_companies", "analyze_historical_performance",
    ])
    for name in capabilities["handler_capabilities"]:
        assert callable(get_handler(name))
    assert get_handler("generate_research_report") is None
    assert len(list_capabilities()) == 5
    task_capabilities = {
        capability for definition in TASK_DEFINITIONS.values() for capability in definition["capabilities"]
    }
    assert task_capabilities == {
        "calculate_financial_metric", "analyze_financial_statements",
        "compare_companies", "analyze_historical_performance",
    }
    assert set(CAPABILITIES) == task_capabilities | {"generate_research_report"}
    assert get_capability("calculate_financial_metric")["skill"] == "financial-calculator"
    assert get_task_definition("company_analysis")["company_scope"] == "one"
    with pytest.raises(KeyError):
        get_capability("not_registered")
    with pytest.raises(KeyError):
        get_task_definition("not_registered")
    with pytest.raises(KeyError):
        register_handler("not_registered", lambda *args, **kwargs: None)
    # Metadata returned to callers is a copy.
    capabilities["task_types"].append("mutated")
    assert "mutated" not in get_capabilities()["task_types"]


def test_examples_are_present_synthetic_and_validate():
    expected = (
        "calculation_wacc.json", "company_analysis.json", "company_comparison.json",
        "historical_performance.json", "comprehensive_research.json",
        "data/aaa_financials.json", "data/hk0700_financials.json", "data/snapshots.csv",
        "data/aaa_prices.csv", "data/hk0700_prices.csv", "data/aaa_benchmark_prices.csv",
    )
    for name in expected:
        assert (EXAMPLES / name).is_file(), name
    assistant = FinancialResearchAssistant()
    for name in expected[:5]:
        plan = json.loads((EXAMPLES / name).read_text(encoding="utf-8"))
        validation = assistant.validate_plan(plan, base_dir=EXAMPLES)
        assert validation["valid"] is True, (name, validation["errors"])
        assert validation["missing_inputs"] == [], (name, validation["missing_inputs"])
        assert validation["steps"], name
    assert "synthetic" in (EXAMPLES / "README.md").read_text(encoding="utf-8").lower()
    for name in expected[:5]:
        assert "synthetic" in (EXAMPLES / name).read_text(encoding="utf-8").lower(), name
    for name in ("data/snapshots.csv", "data/aaa_prices.csv", "data/hk0700_prices.csv", "data/aaa_benchmark_prices.csv"):
        assert "synthetic" in (EXAMPLES / name).read_text(encoding="utf-8").lower(), name


def test_runtime_package_has_no_network_or_heavy_dependencies():
    allowed = {
        "__future__", "argparse", "copy", "json", "math", "pathlib", "re", "sys", "typing",
        "financial_calculator", "stock_comparison", "financial_research_assistant",
    }
    forbidden = {
        "socket", "http", "urllib", "requests", "httpx", "aiohttp", "ftplib", "ssl",
        "yfinance", "pandas", "numpy", "openai", "anthropic", "langchain", "crewai",
        "autogen", "scipy", "subprocess", "os",
    }
    imported: set[str] = set()
    scripts_dir = SKILL_DIR / "scripts"
    for path in scripts_dir.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                imported.add(node.module.split(".")[0])
    assert not (imported & forbidden), f"forbidden imports: {imported & forbidden}"
    non_stdlib = {name for name in imported if name not in sys.stdlib_module_names and name not in ("financial_calculator", "stock_comparison", "financial_research_assistant")}
    assert non_stdlib == set(), f"unexpected third-party imports: {non_stdlib}"
    unexpected = imported - allowed
    assert unexpected == set(), f"unexpected imports: {unexpected}"


def test_no_scraping_or_external_data_api_strings_in_runtime_code():
    code = "\n".join(
        path.read_text(encoding="utf-8") for path in (SKILL_DIR / "scripts").rglob("*.py")
    ).lower()
    for token in (
        "yfinance", "alpha vantage", "alphavantage", "financialmodelingprep", "api_key",
        "scrape", "urlopen", "requests.get", "requests.post", "httpx", "aiohttp",
        "openai", "anthropic", "langchain", "crewai", "autogen", "os.system",
        "subprocess", "socket.socket", "eval(", "exec(", "__import__",
    ):
        assert token not in code, f"runtime code contains forbidden token: {token}"
