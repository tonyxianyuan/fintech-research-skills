"""Structural validation of the Skill, its registry metadata and documentation."""
from __future__ import annotations

import json
import pathlib

import pytest

from financial_calculator import (
    CALCULATIONS,
    CATEGORIES,
    Calculator,
    describe_calculation,
    list_calculations,
    list_specs,
)

ROOT = pathlib.Path(__file__).resolve().parents[1]
SKILL_DIR = ROOT / "skills" / "financial-calculator"
SKILL_MD = SKILL_DIR / "SKILL.md"
REFERENCE_FILES = ("conventions.md", "formulas.md", "ratio-definitions.md")

DELIVERED_FILES = [
    SKILL_MD,
    *(SKILL_DIR / "references" / name for name in REFERENCE_FILES),
    *(SKILL_DIR / "scripts" / "financial_calculator").glob("*.py"),
    SKILL_DIR / "scripts" / "calculate.py",
    ROOT / "README.md",
    ROOT / "requirements.txt",
    ROOT / "pytest.ini",
    ROOT / "examples" / "natural_language_requests.md",
    ROOT / "examples" / "demo.py",
    *(ROOT / "tests").glob("*.py"),
]


def _frontmatter(text: str) -> dict:
    assert text.startswith("---\n"), "SKILL.md must start with YAML frontmatter"
    end = text.find("\n---\n", 4)
    assert end != -1, "SKILL.md frontmatter is not closed"
    block = text[4:end]
    data = {}
    current = None
    for line in block.splitlines():
        if line.startswith(" ") and current:
            data[current] += " " + line.strip()
        elif ":" in line:
            key, value = line.split(":", 1)
            current = key.strip()
            data[current] = value.strip()
    return data


def test_skill_md_exists_with_valid_frontmatter():
    text = SKILL_MD.read_text(encoding="utf-8")
    meta = _frontmatter(text)
    assert set(meta) == {"name", "description"}
    assert meta["name"] == "financial-calculator"
    assert len(meta["description"]) > 100
    assert "Use when" in meta["description"]


def test_skill_md_has_required_sections():
    text = SKILL_MD.read_text(encoding="utf-8")
    for heading in (
        "## When to use this skill",
        "## Workflow",
        "## Running calculations",
        "## Calculation catalog",
        "## Input validation requirements",
        "## Output contract",
        "## Error handling instructions",
        "## References",
    ):
        assert heading in text, f"missing section: {heading}"


def test_referenced_files_exist():
    text = SKILL_MD.read_text(encoding="utf-8")
    for name in REFERENCE_FILES:
        assert f"references/{name}" in text
        assert (SKILL_DIR / "references" / name).is_file()
    assert "scripts/calculate.py" in text
    assert (SKILL_DIR / "scripts" / "calculate.py").is_file()
    assert "scripts/financial_calculator/" in text


def test_every_calculation_is_documented():
    skill_text = SKILL_MD.read_text(encoding="utf-8")
    reference_text = "\n".join(
        (SKILL_DIR / "references" / name).read_text(encoding="utf-8") for name in REFERENCE_FILES
    )
    for name in list_calculations():
        assert f"`{name}`" in skill_text, f"{name} missing from SKILL.md catalog"
        assert f"`{name}`" in reference_text, f"{name} missing from references/ documentation"


def test_registry_metadata_is_complete():
    required_keys = {
        "name",
        "category",
        "title",
        "description",
        "formula",
        "rate_convention",
        "parameters",
        "outputs",
        "assumptions",
        "primary_output",
    }
    for name in list_calculations():
        spec = CALCULATIONS[name]
        assert required_keys <= set(spec), f"{name} spec missing keys"
        assert spec["name"] == name
        assert spec["category"] in CATEGORIES
        assert spec["title"] and spec["description"]
        assert spec["formula"] and spec["rate_convention"]
        assert isinstance(spec["assumptions"], list) and spec["assumptions"]
        assert isinstance(spec["parameters"], dict) and spec["parameters"]
        assert isinstance(spec["outputs"], dict) and spec["outputs"]
        for param_name, meta in spec["parameters"].items():
            for key in ("type", "kind", "required", "unit", "description"):
                assert key in meta, f"{name}.{param_name} missing '{key}'"
            assert isinstance(meta["required"], bool)
            assert meta["unit"] and meta["description"]
        for output_name, meta in spec["outputs"].items():
            assert meta.get("unit") and meta.get("description"), f"{name}.{output_name} missing unit/description"
        primary = spec["primary_output"]
        assert primary is None or primary in spec["outputs"], f"{name} primary_output not in outputs"
        json.dumps(spec, allow_nan=False)


def test_registry_functions_are_callable():
    for name in list_calculations():
        assert callable(getattr(Calculator, "calculate"))
        # Calling with an empty dict must fail with a structured error, not a TypeError.
        from financial_calculator.core import CalculationError

        try:
            Calculator.calculate(name, {})
        except CalculationError:
            pass
        except Exception as exc:  # pragma: no cover - failure path
            pytest.fail(f"{name} raised unexpected {type(exc).__name__}: {exc}")


def test_registry_has_expected_categories_and_sizes():
    assert len(CALCULATIONS) == 56
    assert len(list_specs()) == 56
    assert {spec["category"] for spec in list_specs()} == set(CATEGORIES)
    for name in CALCULATIONS:
        assert isinstance(describe_calculation(name), dict)


def test_readme_and_examples_exist():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "Financial Calculator" in readme
    assert "pytest" in readme
    assert (ROOT / "examples" / "natural_language_requests.md").is_file()
    assert (ROOT / "examples" / "demo.py").is_file()


def test_delivered_files_are_english_only_ascii():
    for path in DELIVERED_FILES:
        assert path.is_file(), f"missing deliverable: {path}"
        try:
            path.read_text(encoding="ascii")
        except UnicodeDecodeError as exc:  # pragma: no cover - failure path
            pytest.fail(f"{path.relative_to(ROOT)} contains non-ASCII characters: {exc}")


def test_runtime_package_uses_standard_library_only():
    scripts = SKILL_DIR / "scripts"
    allowed = {
        "__future__",
        "argparse",
        "calendar",
        "copy",
        "datetime",
        "json",
        "math",
        "os",
        "sys",
        "typing",
        "financial_calculator",
    }
    import ast

    for path in scripts.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name.split(".")[0] in allowed, f"{path.name} imports {alias.name}"
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                assert node.module.split(".")[0] in allowed, f"{path.name} imports {node.module}"
