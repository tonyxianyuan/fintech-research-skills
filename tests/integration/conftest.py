"""Optional local integration tests against real third-party annual reports.

Real reports are never redistributed with this repository. These tests are
skipped by default and only run when the user supplies the local files under
``tests/fixtures/<company>/annual_report.pdf`` and passes
``--run-real-reports``. Expected SHA-256 digests are documented in
``tests/integration/README.md`` and verified before execution.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures"
GOLDEN = ROOT / "tests" / "golden"

for entry in (
    ROOT / "tests" / "fsa",
    ROOT / "tests" / "fra",
    ROOT / "tests" / "sc",
    ROOT / "skills" / "financial-calculator" / "scripts",
    ROOT / "skills" / "financial-statement-analyzer" / "scripts",
    ROOT / "skills" / "stock-comparison" / "scripts",
    ROOT / "skills" / "financial-research-assistant" / "scripts",
):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

EXPECTED_SHA256 = {
    "guardant": "5278e49c46735e0d41c5a5bd11156f6c6d2248d5072ad1fd008406e336dc430d",
    "tempus": "f4bf65b3b9dd53a304a9bf89eb333f739db9717af808b995a255aa375b2a2c30",
    "tencent": "2a7547168077c3d9994af673125e77612e8656bc0f17ad189371d7e4088f4e98",
    "xiaomi": "b787f0290513e48a95078ed2a68dc1e240da68d204e5dd9aedc59b66a7c75ec2",
}
GOLDEN_FILES = ("guardant.json", "tempus.json", "tencent.json", "xiaomi.json")
_TICKERS = {
    "guardant": "GH",
    "tempus": "TEM",
    "tencent": "0700.HK",
    "xiaomi": "1810.HK",
}


def _report_path(company: str) -> pathlib.Path:
    return FIXTURES / company / "annual_report.pdf"


def _sha256(path: pathlib.Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _missing_real_assets() -> list[str]:
    missing: list[str] = []
    for company in EXPECTED_SHA256:
        path = _report_path(company)
        if not path.is_file():
            missing.append(f"tests/fixtures/{company}/annual_report.pdf")
    for name in GOLDEN_FILES:
        if not (GOLDEN / name).is_file():
            missing.append(f"tests/golden/{name}")
    return missing


def pytest_addoption(parser):
    parser.addoption(
        "--run-real-reports",
        action="store_true",
        default=False,
        help="run optional local integration tests that require user-supplied real annual reports",
    )


def pytest_collection_modifyitems(config, items):
    selected = config.getoption("--run-real-reports")
    missing = _missing_real_assets()
    for item in items:
        if "real_reports" not in item.keywords:
            continue
        if not selected:
            item.add_marker(pytest.mark.skip(
                reason="optional local real-report integration tests; pass --run-real-reports with local fixtures",
            ))
        elif missing:
            item.add_marker(pytest.mark.skip(
                reason="local real-report fixtures are missing: " + ", ".join(missing),
            ))


@pytest.fixture(scope="session", autouse=True)
def verify_real_report_checksums() -> None:
    """Fail loudly when a supplied local report does not match the audited digest."""
    for company, expected in EXPECTED_SHA256.items():
        path = _report_path(company)
        if not path.is_file():
            continue
        actual = _sha256(path)
        assert actual == expected, (
            f"SHA-256 mismatch for {path}: expected {expected}, got {actual}. "
            "Supply the exact annual report edition documented in tests/integration/README.md."
        )


@pytest.fixture(scope="session")
def analyzer():
    from financial_statement_analyzer import FinancialStatementAnalyzer

    return FinancialStatementAnalyzer()


@pytest.fixture(scope="session")
def golden() -> dict[str, dict]:
    return {
        name: json.loads((GOLDEN / f"{name}.json").read_text(encoding="utf-8"))
        for name in ("guardant", "tempus", "tencent", "xiaomi")
    }


@pytest.fixture(scope="session")
def report_results(analyzer) -> dict[str, dict]:
    results: dict[str, dict] = {}
    for name, ticker in _TICKERS.items():
        results[name] = analyzer.analyze(_report_path(name), ticker=ticker)
    return results


@pytest.fixture(scope="session")
def guardant_result(report_results) -> dict:
    return report_results["guardant"]


@pytest.fixture(scope="session")
def tempus_result(report_results) -> dict:
    return report_results["tempus"]


@pytest.fixture(scope="session")
def tencent_result(report_results) -> dict:
    return report_results["tencent"]


@pytest.fixture(scope="session")
def xiaomi_result(report_results) -> dict:
    return report_results["xiaomi"]
