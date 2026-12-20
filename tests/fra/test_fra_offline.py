"""Offline execution and independent import tests."""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys

import pytest

from fra_helpers import EXAMPLES, ROOT, comprehensive_plan


def test_full_workflow_never_uses_network(monkeypatch, assistant):
    import socket
    import urllib.request

    def blocked(*args, **kwargs):
        raise AssertionError("network access was attempted")

    monkeypatch.setattr(socket, "socket", blocked)
    monkeypatch.setattr(socket, "create_connection", blocked)
    monkeypatch.setattr(urllib.request, "urlopen", blocked)

    result = assistant.execute(comprehensive_plan(), base_dir=EXAMPLES)
    assert result["status"] == "completed"
    assert result["verification"]["valid"] is True
    assert result["errors"] == []
    assert result["evidence"] and result["findings"]


def test_independent_import_and_execution_in_subprocess(tmp_path):
    scripts_dir = ROOT / "skills" / "financial-research-assistant" / "scripts"
    code = "\n".join([
        "import json, sys",
        f"sys.path.insert(0, r'{scripts_dir}')",
        "from financial_research_assistant import FinancialResearchAssistant",
        "assistant = FinancialResearchAssistant()",
        "calc = assistant.execute({",
        "    'task_type': 'financial_calculation',",
        "    'calculation': 'npv',",
        "    'inputs': {'cash_flows': [-100, 60, 60], 'rate': 0.1},",
        "})",
        "assert calc['status'] == 'completed'",
        "assert calc['verification']['valid'] is True",
        f"plan = json.loads(open(r'{EXAMPLES / 'comprehensive_research.json'}', encoding='utf-8').read())",
        f"result = assistant.execute(plan, base_dir=r'{EXAMPLES}')",
        "assert result['status'] == 'completed', result['errors']",
        "assert result['verification']['valid'] is True",
        "assert set(result['completed_modules']) == {'financial_analysis', 'valuation_analysis', 'historical_performance', 'risk_analysis'}",
        "report = assistant.generate_report(result, format='markdown')",
        "assert '## 1. Executive Summary' in report",
        "print('INDEPENDENT_IMPORT_OK')",
    ])
    env = os.environ.copy()
    env["PYTHONPATH"] = ""
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=str(tmp_path),
        env=env,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
    assert "INDEPENDENT_IMPORT_OK" in proc.stdout


def test_no_llm_or_network_modules_imported_by_runtime_package():
    scripts_dir = ROOT / "skills" / "financial-research-assistant" / "scripts"
    code = "\n".join([
        "import sys",
        f"sys.path.insert(0, r'{scripts_dir}')",
        "from financial_research_assistant import FinancialResearchAssistant",
        "assistant = FinancialResearchAssistant()",
        "result = assistant.execute({'task_type': 'financial_calculation', 'calculation': 'npv', 'inputs': {'cash_flows': [-100, 60, 60], 'rate': 0.1}})",
        "assert result['status'] == 'completed'",
        "forbidden = ['requests', 'httpx', 'aiohttp', 'openai', 'anthropic', 'langchain', 'crewai', 'autogen', 'yfinance', 'pandas', 'numpy', 'scipy']",
        "loaded = [name for name in forbidden if name in sys.modules]",
        "assert not loaded, loaded",
        "print('NO_FORBIDDEN_MODULES')",
    ])
    env = os.environ.copy()
    env["PYTHONPATH"] = ""
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
    assert "NO_FORBIDDEN_MODULES" in proc.stdout
