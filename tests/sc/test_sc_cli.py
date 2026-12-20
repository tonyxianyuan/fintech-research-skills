"""CLI tests for skills/stock-comparison/scripts/compare.py."""
from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

import compare as compare_cli
from sc_helpers import EXAMPLES, ROOT, base_payload, make_snapshot, price_rows, write_json_file


def _write_config(directory, payload, name="comparison.json"):
    path = directory / name
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _example_json(args_capsys):
    output = args_capsys.readouterr().out
    return json.loads(output)


def test_cli_runs_example_config_with_relative_paths(capsys):
    exit_code = compare_cli.main(["--config", str(EXAMPLES / "comparison_config.json")])
    assert exit_code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "ok"
    assert payload["mode"] == "fundamentals_and_historical_performance"
    assert [company["ticker"] for company in payload["companies"]] == ["AAA", "0700.HK"]
    assert payload["financial_comparisons"]["profitability"]["gross_margin"]["status"] == "computed"
    assert payload["valuation_comparisons"]["market_cap"]["status"] == "computed"
    assert payload["comparison_results"]["key_differences"]


def test_cli_markdown_output_file(tmp_path, capsys):
    report_path = tmp_path / "report.md"
    exit_code = compare_cli.main([
        "--config", str(EXAMPLES / "comparison_config.json"),
        "--format", "markdown",
        "--output", str(report_path),
    ])
    assert exit_code == 0
    status = json.loads(capsys.readouterr().out)
    assert status == {"ok": True, "format": "markdown", "output": str(report_path)}
    markdown = report_path.read_text(encoding="utf-8")
    assert "# Stock Comparison Report" in markdown
    assert "## 10. Key Differences" in markdown
    assert "## 12. Sources and Methodology" in markdown


def test_cli_config_format_and_cli_override(tmp_path, capsys):
    config = json.loads((EXAMPLES / "comparison_config.json").read_text(encoding="utf-8"))
    config["format"] = "markdown"
    # Relative paths in the copied config resolve against tmp_path, so make them absolute.
    config["financial_data"] = {key: str(EXAMPLES / value) for key, value in config["financial_data"].items()}
    config["market_data"]["snapshots"] = str(EXAMPLES / config["market_data"]["snapshots"])
    config["market_data"]["prices"] = {key: str(EXAMPLES / value) for key, value in config["market_data"]["prices"].items()}
    config["market_data"]["benchmarks"] = {key: str(EXAMPLES / value) for key, value in config["market_data"]["benchmarks"].items()}
    path = _write_config(tmp_path, config)
    assert compare_cli.main(["--config", str(path)]) == 0
    assert capsys.readouterr().out.startswith("# Stock Comparison Report")

    assert compare_cli.main(["--config", str(path), "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "ok"


def test_cli_errors_are_structured_json(capsys, tmp_path):
    exit_code = compare_cli.main(["--config", str(tmp_path / "missing.json")])
    assert exit_code == 1
    error = json.loads(capsys.readouterr().out)
    assert error["ok"] is False
    assert error["error"]["code"] == "config_not_found"

    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{not valid json", encoding="utf-8")
    assert compare_cli.main(["--config", str(bad_json)]) == 1
    error = json.loads(capsys.readouterr().out)
    assert error["error"]["code"] == "invalid_config"

    unknown_key = _write_config(tmp_path, {"companies": ["AAA", "BBB"], "surprise": True}, "unknown.json")
    assert compare_cli.main(["--config", str(unknown_key)]) == 1
    error = json.loads(capsys.readouterr().out)
    assert error["error"]["code"] == "invalid_config"
    assert "surprise" in error["error"]["message"]

    no_companies = _write_config(tmp_path, {"financial_data": {}}, "nocompanies.json")
    assert compare_cli.main(["--config", str(no_companies)]) == 1
    error = json.loads(capsys.readouterr().out)
    assert error["error"]["code"] == "invalid_config"

    missing_data = _write_config(tmp_path, {"companies": ["AAA", "BBB"], "mode": "fundamentals"}, "missing.json")
    assert compare_cli.main(["--config", str(missing_data)]) == 1
    error = json.loads(capsys.readouterr().out)
    assert error["error"]["code"] == "missing_financial_data"


def test_cli_usage_error_exit_code_two(capsys):
    with pytest.raises(SystemExit) as excinfo:
        compare_cli.main([])
    assert excinfo.value.code == 2


def test_cli_resolves_paths_relative_to_config_directory(tmp_path, capsys):
    write_json_file(tmp_path, "a.json", base_payload(company_name="Alpha Test Inc."))
    write_json_file(tmp_path, "b.json", base_payload(company_name="Beta Test Inc.", revenue=1500.0))
    (tmp_path / "snapshots.json").write_text(json.dumps({"AAA": make_snapshot(), "BBB": make_snapshot(ticker="BBB", price=20.0)}), encoding="utf-8")
    (tmp_path / "prices.json").write_text(json.dumps({"AAA": price_rows("AAA"), "BBB": price_rows("BBB")}), encoding="utf-8")
    config_path = _write_config(tmp_path, {
        "companies": ["AAA", "BBB"],
        "financial_data": {"AAA": "a.json", "BBB": "b.json"},
        "market_data": {"snapshots": "snapshots.json", "prices": {"AAA": "prices.json", "BBB": "prices.json"}},
    })
    assert compare_cli.main(["--config", str(config_path)]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["mode"] == "fundamentals_and_historical_performance"
    assert payload["valuation_comparisons"]["pe_ratio"]["status"] == "computed"


def test_cli_runs_as_subprocess(capsys):
    process = subprocess.run(
        [sys.executable, str(ROOT / "skills" / "stock-comparison" / "scripts" / "compare.py"),
         "--config", str(EXAMPLES / "comparison_config.json")],
        capture_output=True, text=True, encoding="utf-8", timeout=120,
    )
    assert process.returncode == 0, process.stderr
    payload = json.loads(process.stdout)
    assert payload["status"] == "ok"
    assert payload["mode"] == "fundamentals_and_historical_performance"


def test_package_imports_without_repository_pythonpath(tmp_path):
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / "skills" / "stock-comparison" / "scripts")
    process = subprocess.run(
        [sys.executable, "-c",
         "from stock_comparison import StockComparator, get_capabilities; "
         "print(get_capabilities()['name']); print(StockComparator.__name__)"],
        cwd=str(tmp_path), env=env, capture_output=True, text=True, encoding="utf-8", timeout=60,
    )
    assert process.returncode == 0, process.stderr
    assert process.stdout.splitlines() == ["stock-comparison", "StockComparator"]
