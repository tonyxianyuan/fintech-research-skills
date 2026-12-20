"""Validation and data-quality tests using synthetic normalized payloads."""
from __future__ import annotations

import pytest

from helpers import base_payload, normalized_payload, write_json

from financial_statement_analyzer import FinancialStatementAnalyzer


def _analyze(tmp_path, analyzer, payload):
    path = write_json(tmp_path, "statement.json", payload)
    return analyzer.analyze(path)


def _checks(result, name):
    return [check for check in result["validation"]["checks"] if check["check"] == name]


def test_all_identities_pass_for_consistent_statements(tmp_path, analyzer):
    result = _analyze(tmp_path, analyzer, base_payload())
    summary = result["validation"]["summary"]
    assert summary["fail"] == 0
    assert summary["warning"] == 0
    assert summary["skipped"] == 0
    assert summary["pass"] == summary["total"] == 13
    bs = _checks(result, "balance_sheet_identity")
    assert [c["status"] for c in bs] == ["pass", "pass"]
    assert all(c["difference"] == 0 for c in bs)
    gp = _checks(result, "gross_profit_identity")
    assert all(c["status"] == "pass" for c in gp)
    assert all(c["difference"] == 0 for c in gp)
    cash = _checks(result, "cash_flow_reconciliation")
    assert all(c["status"] == "pass" for c in cash)
    roll = _checks(result, "cash_rollforward")
    assert all(c["status"] == "pass" for c in roll)


def test_balance_sheet_identity_failure_is_reported_not_hidden(tmp_path, analyzer):
    payload = base_payload(balance={"total_assets": {"FY2025": 1050.0, "FY2024": 860.0}})
    result = _analyze(tmp_path, analyzer, payload)
    checks = {c["period"]: c for c in _checks(result, "balance_sheet_identity")}
    assert checks["FY2025"]["status"] == "fail"
    assert checks["FY2025"]["difference"] == pytest.approx(50.0)
    assert "exceeds tolerance" in checks["FY2025"]["message"]
    assert checks["FY2024"]["status"] == "pass"
    assert result["validation"]["summary"]["fail"] == 1
    # Extracted values are never silently modified by validation.
    assert result["statements"]["balance_sheet"]["fields"]["total_assets"]["values"]["FY2025"] == 1050.0


def test_rounding_tolerance_allows_small_differences(tmp_path, analyzer):
    # total assets 1000.5 vs liabilities+equity 1000 -> difference 0.5, tolerance max(2, 1.0) = 2.
    payload = normalized_payload(
        income={"revenue": {"FY2025": 100.0, "FY2024": 90.0}},
        balance={
            "total_assets": {"FY2025": 1000.5, "FY2024": 900.0},
            "total_liabilities": {"FY2025": 470.0, "FY2024": 390.0},
            "total_equity": {"FY2025": 530.0, "FY2024": 510.0},
        },
    )
    result = _analyze(tmp_path, analyzer, payload)
    check = {c["period"]: c for c in _checks(result, "balance_sheet_identity")}["FY2025"]
    assert check["status"] == "pass"
    assert check["difference"] == pytest.approx(0.5)
    assert check["tolerance"] == pytest.approx(2.0)
    # Unit scale increases the absolute tolerance in currency units.
    payload_scaled = normalized_payload(
        income={"revenue": {"FY2025": 1000.0, "FY2024": 900.0}},
        balance={
            "total_assets": {"FY2025": 1000.5, "FY2024": 900.0},
            "total_liabilities": {"FY2025": 470.0, "FY2024": 390.0},
            "total_equity": {"FY2025": 530.0, "FY2024": 510.0},
        },
        unit_scale=1000.0, reporting_unit="thousands",
    )
    result_scaled = _analyze(tmp_path, analyzer, payload_scaled)
    check_scaled = {c["period"]: c for c in _checks(result_scaled, "balance_sheet_identity")}["FY2025"]
    assert check_scaled["tolerance"] == pytest.approx(2000.0)
    assert check_scaled["status"] == "pass"


def test_gross_profit_identity_failure(tmp_path, analyzer):
    payload = base_payload(income={"gross_profit": {"FY2025": 450.0, "FY2024": 300.0}})
    result = _analyze(tmp_path, analyzer, payload)
    checks = {c["period"]: c for c in _checks(result, "gross_profit_identity")}
    assert checks["FY2025"]["status"] == "fail"
    assert checks["FY2025"]["difference"] == pytest.approx(50.0)
    assert checks["FY2024"]["status"] == "pass"


def test_gross_profit_check_is_skipped_when_gross_profit_absent_from_payload(tmp_path, analyzer):
    payload = base_payload()
    del payload["statements"]["income_statement"]["fields"]["gross_profit"]
    result = _analyze(tmp_path, analyzer, payload)
    checks = {c["period"]: c for c in _checks(result, "gross_profit_identity")}
    assert checks["FY2025"]["status"] == "skipped"
    assert "gross_profit" in checks["FY2025"]["missing_fields"]
    # Derived gross profit in parsed statements is covered in test_normalization.py.
    assert result["statements"]["income_statement"]["fields"]["revenue"]["values"]["FY2025"] == 1000.0


def test_cash_reconciliation_accepts_both_fx_conventions(tmp_path, analyzer):
    # Convention A: net change excludes FX (base). Convention B: net change includes FX.
    payload = base_payload(
        cash={
            "effect_of_exchange_rate_on_cash": {"FY2025": 5.0, "FY2024": -4.0},
            "net_change_in_cash": {"FY2025": 75.0, "FY2024": 56.0},
            "cash_end_of_period": {"FY2025": 305.0, "FY2024": 226.0},
        }
    )
    result = _analyze(tmp_path, analyzer, payload)
    reconciliation = _checks(result, "cash_flow_reconciliation")
    assert all(c["status"] == "pass" for c in reconciliation)
    fy2025 = next(c for c in reconciliation if c["period"] == "FY2025")
    assert fy2025["fx_included_in_match"] is True
    assert fy2025["difference_with_fx"] == pytest.approx(0.0)
    roll = _checks(result, "cash_rollforward")
    assert all(c["status"] == "pass" for c in roll)


def test_cash_reconciliation_failure_is_flagged(tmp_path, analyzer):
    payload = base_payload(cash={"net_change_in_cash": {"FY2025": 100.0, "FY2024": 60.0}})
    result = _analyze(tmp_path, analyzer, payload)
    checks = {c["period"]: c for c in _checks(result, "cash_flow_reconciliation")}
    assert checks["FY2025"]["status"] == "fail"
    assert checks["FY2024"]["status"] == "pass"
    assert "does not reconcile" in checks["FY2025"]["message"]
    assert result["validation"]["summary"]["fail"] >= 1


def test_currency_and_unit_consistency(tmp_path, analyzer):
    payload = base_payload()
    payload["statements"]["balance_sheet"]["currency"] = "HKD"
    payload["statements"]["cash_flow"]["unit_scale"] = 1000.0
    result = _analyze(tmp_path, analyzer, payload)
    checks = {c["check"]: c for c in result["validation"]["checks"] if c["check"] in ("currency_consistency", "unit_consistency")}
    assert checks["currency_consistency"]["status"] == "fail"
    assert "different currencies" in checks["currency_consistency"]["message"]
    assert checks["unit_consistency"]["status"] == "warning"


def test_period_alignment_warning_when_statements_differ(tmp_path, analyzer):
    payload = base_payload()
    payload["statements"]["balance_sheet"]["periods"] = ["FY2025"]
    for field in payload["statements"]["balance_sheet"]["fields"].values():
        field["values"].pop("FY2024", None)
    result = _analyze(tmp_path, analyzer, payload)
    check = next(c for c in result["validation"]["checks"] if c["check"] == "period_alignment")
    assert check["status"] == "warning"
    assert "balance_sheet" in check["mismatches"]
    # Balance sheet identity for FY2024 is skipped because values are absent.
    bs_checks = {c["period"]: c for c in _checks(result, "balance_sheet_identity")}
    assert bs_checks["FY2024"]["status"] == "skipped"
    assert "missing: total_assets" in bs_checks["FY2024"]["message"]


def test_missing_statement_produces_warning_and_missing_data(tmp_path, analyzer):
    payload = base_payload()
    del payload["statements"]["cash_flow"]
    result = _analyze(tmp_path, analyzer, payload)
    coverage = next(c for c in result["validation"]["checks"] if c["check"] == "statement_coverage")
    assert coverage["status"] == "warning"
    assert coverage["missing_statements"] == ["cash_flow"]
    missing_cash = [item for item in result["missing_data"] if item["statement"] == "cash_flow"]
    assert missing_cash == [{"statement": "cash_flow", "field": None, "period": None, "reason": "statement not located in the document"}]
    # Cash-flow checks are skipped, not failed.
    assert all(c["status"] == "skipped" for c in _checks(result, "cash_flow_reconciliation"))
    # Cash flow ratios are skipped with a clear reason.
    assert result["ratios"]["FY2025"]["cash_flow"]["free_cash_flow"]["status"] == "skipped"


def test_missing_fields_are_listed_per_period(tmp_path, analyzer):
    payload = base_payload()
    del payload["statements"]["balance_sheet"]["fields"]["inventory"]
    result = _analyze(tmp_path, analyzer, payload)
    inventory_missing = [item for item in result["missing_data"] if item["field"] == "inventory"]
    assert {item["period"] for item in inventory_missing} == {"FY2025", "FY2024"}
    assert all(item["reason"] == "field not reported or not mapped in the located statement" for item in inventory_missing)
    quick = result["ratios"]["FY2025"]["liquidity"]["quick_ratio"]
    assert quick["status"] == "skipped"
    assert "inventory" in quick["reason"].lower()


def test_unit_detection_warning_for_undetected_unit(tmp_path, analyzer):
    payload = base_payload()
    for statement in payload["statements"].values():
        statement.pop("unit_scale", None)
        statement.pop("reporting_unit", None)
    result = _analyze(tmp_path, analyzer, payload)
    check = next(c for c in result["validation"]["checks"] if c["check"] == "unit_detection")
    assert check["status"] == "warning"
    assert result["statements"]["income_statement"]["unit_scale"] == 1.0

    # Base payload declares unit_scale explicitly (provided_json) so the dedicated
    # undetected path is fully covered through PDF/CSV extraction tests.
