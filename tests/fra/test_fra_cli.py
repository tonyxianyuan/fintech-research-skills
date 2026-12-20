"""CLI behavior tests for research.py."""
from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess
import sys

import pytest

from fra_helpers import (
    EXAMPLES,
    ROOT,
    base_payload,
    price_rows,
    two_payloads,
    write_plan,
)

CLI = ROOT / "skills" / "financial-research-assistant" / "scripts" / "research.py"


def run_cli(config_path: pathlib.Path, *args: str, cwd: pathlib.Path | None = None):
    return subprocess.run(
        [sys.executable, str(CLI), "--config", str(config_path), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=str(cwd or ROOT),
    )


@pytest.mark.parametrize("name", [
    "calculation_wacc.json",
    "company_analysis.json",
    "company_comparison.json",
    "historical_performance.json",
    "comprehensive_research.json",
])
def test_cli_runs_all_example_plans(name):
    proc = run_cli(EXAMPLES / name)
    assert proc.returncode == 0, proc.stderr or proc.stdout[:1000]
    if proc.stdout.lstrip().startswith("{"):
        payload = json.loads(proc.stdout)
        assert payload["status"] == "completed"
        assert payload["verification"]["valid"] is True
        assert payload["errors"] == []
    else:
        assert proc.stdout.startswith("# Financial Research Report")
        assert "## 1. Executive Summary" in proc.stdout
        assert "Status: **completed**" in proc.stdout


def test_cli_output_file_and_relative_paths(tmp_path):
    base = tmp_path / "work"
    data = base / "data"
    data.mkdir(parents=True)
    shutil.copyfile(EXAMPLES / "data" / "aaa_financials.json", data / "aaa_financials.json")
    plan = {
        "request_id": "cli-output-001",
        "task_type": "company_analysis",
        "companies": [{"ticker": "AAA", "financial_report": "data/aaa_financials.json"}],
        "output": {"format": "json", "language": "en"},
    }
    config = write_plan(base / "plan.json", plan)
    proc = run_cli(config, "--output", "out/report.json", cwd=tmp_path)
    assert proc.returncode == 0, proc.stderr
    summary = json.loads(proc.stdout)
    assert summary["ok"] is True
    assert summary["status"] == "completed"
    assert summary["format"] == "json"
    output_path = pathlib.Path(summary["output"])
    assert output_path == tmp_path / "out" / "report.json"
    assert output_path.is_file()
    payload = json.loads(output_path.read_text(encoding="utf-8"))
    assert payload["status"] == "completed"
    assert payload["verification"]["valid"] is True
    assert payload["evidence"][0]["source"]["document"] == "aaa_financials.json"


def test_cli_format_override_and_markdown_output(tmp_path):
    # Config requests markdown, CLI overrides to JSON.
    proc = run_cli(EXAMPLES / "company_analysis.json", "--format", "json")
    assert proc.returncode == 0
    payload = json.loads(proc.stdout)
    assert payload["status"] == "completed"
    assert payload["results"]["financial_analysis"] is not None

    # Config requests JSON, CLI overrides to Markdown and writes the file.
    out = tmp_path / "report.md"
    calc = run_cli(EXAMPLES / "calculation_wacc.json", "--format", "markdown", "--output", str(out))
    assert calc.returncode == 0
    assert out.read_text(encoding="utf-8").startswith("# Financial Research Report")
    summary = json.loads(calc.stdout)
    assert summary["format"] == "markdown" and summary["ok"] is True


def test_cli_exit_codes_needs_input_partial_failed(tmp_path):
    # needs_input -> exit code 2
    needs_plan = write_plan(tmp_path / "needs.json", {
        "task_type": "company_analysis",
        "companies": [{"ticker": "AAA"}],
        "output": {"format": "json", "language": "en"},
    })
    proc = run_cli(needs_plan)
    assert proc.returncode == 2, proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["status"] == "needs_input"
    assert "companies[0].financial_report" in payload["missing_inputs"]
    assert payload["verification"]["valid"] is True

    # failed plan -> exit code 1
    failed_plan = write_plan(tmp_path / "failed.json", {
        "task_type": "no_such_task",
        "output": {"format": "json", "language": "en"},
    })
    proc = run_cli(failed_plan)
    assert proc.returncode == 1
    payload = json.loads(proc.stdout)
    assert payload["status"] == "failed"
    assert {err["code"] for err in payload["errors"]} == {"unsupported_task_type"}

    # partial -> exit code 3
    data = tmp_path / "data"
    data.mkdir()
    (data / "aaa.json").write_text(json.dumps(base_payload()), encoding="utf-8")
    partial_plan = {
        "task_type": "company_comparison",
        "companies": [
            {"ticker": "AAA", "financial_report": "data/aaa.json"},
            {"ticker": "BBB"},
        ],
        "market_data": {
            "prices": {"AAA": price_rows("AAA"), "BBB": price_rows("BBB")}
        },
        "analysis": {"profitability": True, "historical_performance": True},
        "output": {"format": "json", "language": "en"},
    }
    partial = write_plan(tmp_path / "partial.json", partial_plan)
    proc = run_cli(partial)
    assert proc.returncode == 3, proc.stderr or proc.stdout[:1000]
    payload = json.loads(proc.stdout)
    assert payload["status"] == "partial"
    assert payload["completed_modules"] == ["historical_performance"]
    assert payload["skipped_modules"] == ["financial_analysis"]
    assert "companies[1].financial_report" in payload["missing_inputs"]
    assert payload["verification"]["valid"] is True

    # Partial with --output writes the file, prints a summary and preserves exit code 3.
    out = tmp_path / "partial_out.json"
    proc = run_cli(partial, "--output", str(out))
    assert proc.returncode == 3
    summary = json.loads(proc.stdout)
    assert summary["ok"] is True
    assert summary["status"] == "partial"
    assert json.loads(out.read_text(encoding="utf-8"))["status"] == "partial"


def test_cli_configuration_errors(tmp_path):
    missing = run_cli(tmp_path / "missing.json")
    assert missing.returncode == 1
    payload = json.loads(missing.stdout)
    assert payload["ok"] is False
    assert payload["error"]["code"] == "config_not_found"

    broken = tmp_path / "broken.json"
    broken.write_text("{broken", encoding="utf-8")
    proc = run_cli(broken)
    assert proc.returncode == 1
    payload = json.loads(proc.stdout)
    assert payload["ok"] is False
    assert payload["error"]["code"] == "invalid_config"

    not_object = tmp_path / "list.json"
    not_object.write_text("[1, 2, 3]", encoding="utf-8")
    proc = run_cli(not_object)
    assert proc.returncode == 1
    payload = json.loads(proc.stdout)
    assert payload["error"]["code"] == "invalid_config"


def test_cli_rejects_paths_outside_config_directory(tmp_path):
    base = tmp_path / "base"
    base.mkdir()
    outside = tmp_path / "outside.json"
    outside.write_text(json.dumps(base_payload()), encoding="utf-8")
    config = write_plan(base / "plan.json", {
        "task_type": "company_analysis",
        "companies": [{"ticker": "AAA", "financial_report": "../outside.json"}],
        "output": {"format": "json", "language": "en"},
    })
    proc = run_cli(config, cwd=tmp_path)
    assert proc.returncode == 1
    payload = json.loads(proc.stdout)
    assert payload["status"] == "failed"
    assert {err["code"] for err in payload["errors"]} == {"path_outside_base_dir"}
    assert payload["evidence"] == []


def test_cli_partial_without_output_file_exit_code_and_markdown(tmp_path):
    plan = write_plan(tmp_path / "needs_md.json", {
        "task_type": "company_analysis",
        "companies": [{"ticker": "AAA"}],
        "output": {"format": "markdown", "language": "en"},
    })
    proc = run_cli(plan)
    assert proc.returncode == 2
    assert proc.stdout.startswith("# Financial Research Report")
    assert "companies[0].financial_report" in proc.stdout
    assert "Missing inputs:" in proc.stdout
