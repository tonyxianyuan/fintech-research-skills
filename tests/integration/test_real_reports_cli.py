"""Optional real-report CLI test (local fixtures only)."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
CLI = ROOT / "skills" / "financial-statement-analyzer" / "scripts" / "analyze.py"

pytestmark = pytest.mark.real_reports


def test_cli_json_output_from_real_pdf():
    completed = subprocess.run(
        [
            sys.executable, str(CLI),
            "--input", str(ROOT / "tests" / "fixtures" / "tencent" / "annual_report.pdf"),
            "--ticker", "0700.HK",
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=180,
    )
    assert completed.returncode == 0, completed.stderr
    payload = json.loads(completed.stdout)
    assert payload["company"]["ticker"] == "0700.HK"
    assert payload["company"]["listing_market"] == "HK"
    assert payload["statements"]["income_statement"]["fields"]["revenue"]["values"]["FY2025"] == 751_766_000_000.0
    assert payload["validation"]["summary"]["fail"] == 0
    assert payload["ratios"]["FY2025"]["profitability"]["gross_margin"]["value"] == pytest.approx(422593 / 751766)
