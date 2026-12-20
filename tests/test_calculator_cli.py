"""Tests for the unified Calculator interface, registry and CLI."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

import pytest

from financial_calculator import (
    CALCULATIONS,
    CATEGORIES,
    Calculator,
    InputValidationError,
    calculate,
    describe_calculation,
    list_calculations,
)

ROOT = pathlib.Path(__file__).resolve().parents[1]
CLI = ROOT / "skills" / "financial-calculator" / "scripts" / "calculate.py"


# ---------------------------------------------------------------------------
# Calculator.calculate
# ---------------------------------------------------------------------------

def test_calculate_dispatches_by_name(envelope_check):
    result = envelope_check(Calculator.calculate("npv", {"cash_flows": [-100, 60, 60], "rate": 0.10}), "npv")
    assert result["result"]["npv"] == pytest.approx(4.132231404958678, rel=1e-10)
    assert result["inputs"]["rate_unit_applied"] == "decimal"
    assert result["inputs"]["periods_per_year"] == 1  # normalised default echoed


def test_calculate_module_shortcut():
    assert calculate("fv", {"present_value": 1000, "rate": 0.08, "years": 5})["result"]["future_value"] == pytest.approx(
        1000 * 1.08 ** 5, rel=1e-12
    )


def test_decimal_is_default_and_percentages_are_never_guessed():
    # rate = 8 in decimal mode is 800%, not 8%.
    result = Calculator.calculate("pv", {"future_value": 1000, "rate": 8, "years": 5})
    assert result["result"]["present_value"] == pytest.approx(1000 / 9 ** 5, rel=1e-12)
    assert result["result"]["present_value"] != pytest.approx(680.583241, rel=1e-3)


def test_explicit_percent_conversion_via_argument():
    result = Calculator.calculate(
        "pv", {"future_value": 1000, "rate": 8, "years": 5}, rate_unit="percent"
    )
    assert result["result"]["present_value"] == pytest.approx(1000 / 1.08 ** 5, rel=1e-12)
    assert result["inputs"]["rate"] == pytest.approx(0.08)
    assert result["inputs"]["rate_unit_applied"] == "percent"
    assert any("rate_unit='percent'" in item for item in result["assumptions"])


def test_explicit_percent_conversion_via_inputs_key():
    result = Calculator.calculate(
        "fv", {"present_value": 1000, "rate": 8, "years": 5, "rate_unit": "percent"}
    )
    assert result["result"]["future_value"] == pytest.approx(1000 * 1.08 ** 5, rel=1e-12)


def test_explicit_argument_overrides_embedded_rate_unit():
    result = Calculator.calculate(
        "pv", {"future_value": 1000, "rate": 8, "years": 5, "rate_unit": "percent"}, rate_unit="decimal"
    )
    assert result["result"]["present_value"] == pytest.approx(1000 / 9 ** 5, rel=1e-12)


def test_invalid_rate_unit_rejected():
    with pytest.raises(InputValidationError):
        Calculator.calculate("pv", {"future_value": 1000, "rate": 0.08, "years": 5}, rate_unit="bps")
    with pytest.raises(InputValidationError):
        Calculator.calculate("pv", {"future_value": 1000, "rate": 0.08, "years": 5, "rate_unit": 100})


def test_percent_conversion_applies_only_to_rate_parameters():
    # coupon_rate and ytm convert; years_to_maturity and face_value do not.
    result = Calculator.calculate(
        "bond_price",
        {"face_value": 1000, "coupon_rate": 8, "ytm": 8, "years_to_maturity": 5},
        rate_unit="percent",
    )
    assert result["result"]["price"] == pytest.approx(1000.0, rel=1e-9)
    assert result["inputs"]["coupon_rate"] == pytest.approx(0.08)
    assert result["inputs"]["ytm"] == pytest.approx(0.08)
    assert result["inputs"]["years_to_maturity"] == 5


def test_unknown_calculation_error_lists_available():
    with pytest.raises(InputValidationError) as excinfo:
        Calculator.calculate("npv_typo", {})
    assert "Unknown calculation" in excinfo.value.message
    assert "npv" in excinfo.value.details["available"]


def test_unknown_parameter_rejected():
    with pytest.raises(InputValidationError) as excinfo:
        Calculator.calculate("npv", {"cash_flows": [-100, 50], "rate": 0.1, "discount_rate": 0.1})
    assert excinfo.value.details["unknown"] == ["discount_rate"]
    assert "rate" in excinfo.value.details["allowed_parameters"]


def test_missing_required_parameters_reported():
    with pytest.raises(InputValidationError) as excinfo:
        Calculator.calculate("npv", {"cash_flows": [-100, 50]})
    assert excinfo.value.details["missing"] == ["rate"]
    assert excinfo.value.details["required_parameters"] == ["cash_flows", "rate"]
    assert "periods_per_year" in excinfo.value.details["optional_parameters"]


def test_required_parameter_with_none_is_reported_missing():
    with pytest.raises(InputValidationError) as excinfo:
        Calculator.calculate("npv", {"cash_flows": [-100, 50], "rate": None})
    assert excinfo.value.details["missing"] == ["rate"]


def test_inputs_must_be_mapping():
    with pytest.raises(InputValidationError):
        Calculator.calculate("npv", [1, 2, 3])


def test_value_returns_primary_output():
    assert Calculator.value("npv", {"cash_flows": [-100, 60, 60], "rate": 0.10}) == pytest.approx(
        4.132231404958678, rel=1e-10
    )
    assert Calculator.value("wacc", {"equity_value": 600, "debt_value": 400, "cost_of_equity": 0.12, "cost_of_debt": 0.08, "tax_rate": 0.30}) == pytest.approx(0.0944, rel=1e-12)


def test_value_rejects_calculations_without_primary_output():
    with pytest.raises(InputValidationError):
        Calculator.value("financial_ratios", {"inputs": {"revenue": 1000, "cost_of_goods_sold": 600}})


def test_error_types_propagate_through_calculator():
    from financial_calculator import AmbiguousSolutionError, UndefinedCalculationError

    with pytest.raises(AmbiguousSolutionError):
        Calculator.calculate("irr", {"cash_flows": [-100, 230, -132]})
    with pytest.raises(UndefinedCalculationError):
        Calculator.calculate("sharpe_ratio", {"expected_return": 0.1, "risk_free_rate": 0.03, "volatility": 0.0})


# ---------------------------------------------------------------------------
# Registry metadata
# ---------------------------------------------------------------------------

def test_list_calculations_and_categories():
    names = list_calculations()
    assert len(names) == len(CALCULATIONS) == 56
    assert len(list_calculations("time_value_of_money")) == 12
    assert len(list_calculations("corporate_finance")) == 4
    assert len(list_calculations("investment_valuation")) == 4
    assert len(list_calculations("bond_valuation")) == 12
    assert len(list_calculations("financial_ratios")) == 19
    assert len(list_calculations("portfolio_and_risk")) == 5
    assert sum(len(list_calculations(c)) for c in CATEGORIES) == len(names)
    with pytest.raises(InputValidationError):
        list_calculations("not_a_category")


def test_describe_contains_structured_metadata():
    spec = describe_calculation("irr")
    assert spec["name"] == "irr"
    assert spec["category"] == "time_value_of_money"
    assert spec["rate_convention"]
    assert spec["formula"]
    assert spec["assumptions"]
    assert spec["primary_output"] == "irr_periodic"
    assert spec["parameters"]["cash_flows"]["required"] is True
    assert spec["parameters"]["cash_flows"]["kind"] == "cash_flow"
    assert spec["parameters"]["periods_per_year"]["default"] == 1
    assert "irr_periodic" in spec["outputs"]
    assert "unit" in spec["outputs"]["irr_periodic"]
    json.dumps(spec, allow_nan=False)


def test_describe_returns_a_copy():
    spec = describe_calculation("npv")
    spec["parameters"].clear()
    assert describe_calculation("npv")["parameters"], "registry metadata was mutated by caller"


def test_describe_unknown_calculation():
    with pytest.raises(InputValidationError):
        describe_calculation("does_not_exist")


def test_describe_supports_future_research_assistant_integration():
    # A Research Assistant can enumerate metadata and build a call from required parameters.
    spec = describe_calculation("wacc")
    required = {name: meta for name, meta in spec["parameters"].items() if meta["required"]}
    assert set(required) == {"equity_value", "debt_value", "cost_of_equity", "cost_of_debt", "tax_rate"}
    assert all(meta["kind"] for meta in required.values())
    assert spec["primary_output"] == "wacc"


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def run_cli(*args, stdin_text=None):
    return subprocess.run(
        [sys.executable, str(CLI), *args],
        input=stdin_text,
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=str(ROOT),
    )


def test_cli_list():
    proc = run_cli("--list")
    assert proc.returncode == 0
    payload = json.loads(proc.stdout)
    assert payload["ok"] is True
    assert payload["count"] == 56
    assert "npv" in payload["calculations"]


def test_cli_list_json_metadata():
    proc = run_cli("--list", "--json", "--category", "bond_valuation")
    assert proc.returncode == 0
    payload = json.loads(proc.stdout)
    assert len(payload["calculations"]) == 12
    assert all(item["category"] == "bond_valuation" for item in payload["calculations"])


def test_cli_describe():
    proc = run_cli("--describe", "gordon_growth")
    assert proc.returncode == 0
    payload = json.loads(proc.stdout)
    assert payload["ok"] is True
    assert payload["calculation"]["name"] == "gordon_growth"
    assert payload["calculation"]["parameters"]["required_return"]["unit"] == "decimal (effective annual)"


def test_cli_input_success():
    request = {"calculation": "npv", "inputs": {"cash_flows": [-100, 60, 60], "rate": 0.10}}
    proc = run_cli("--input", json.dumps(request))
    assert proc.returncode == 0
    payload = json.loads(proc.stdout)
    assert payload["ok"] is True
    assert payload["result"]["npv"] == pytest.approx(4.132231404958678, rel=1e-10)
    assert set(payload) >= {"calculation", "inputs", "result", "units", "formula", "assumptions"}


def test_cli_percent_rate_unit_flag_and_embedded():
    request = {"calculation": "pv", "inputs": {"future_value": 1000, "rate": 8, "years": 5}}
    proc = run_cli("--input", json.dumps(request), "--rate-unit", "percent")
    assert proc.returncode == 0
    assert json.loads(proc.stdout)["result"]["present_value"] == pytest.approx(1000 / 1.08 ** 5, rel=1e-12)

    request_with_unit = {
        "calculation": "pv",
        "inputs": {"future_value": 1000, "rate": 8, "years": 5},
        "rate_unit": "percent",
    }
    proc2 = run_cli("--input", json.dumps(request_with_unit))
    assert proc2.returncode == 0
    assert json.loads(proc2.stdout)["result"]["present_value"] == pytest.approx(1000 / 1.08 ** 5, rel=1e-12)


def test_cli_reads_stdin():
    request = {"calculation": "fv", "inputs": {"present_value": 1000, "rate": 0.08, "years": 5}}
    proc = run_cli(stdin_text=json.dumps(request))
    assert proc.returncode == 0
    assert json.loads(proc.stdout)["result"]["future_value"] == pytest.approx(1000 * 1.08 ** 5, rel=1e-12)


def test_cli_calculation_error_json_and_exit_code():
    request = {"calculation": "irr", "inputs": {"cash_flows": [-100, 230, -132]}}
    proc = run_cli("--input", json.dumps(request))
    assert proc.returncode == 1
    payload = json.loads(proc.stdout)
    assert payload["ok"] is False
    assert payload["error"]["type"] == "ambiguous_solution"
    assert payload["error"]["details"]["roots_periodic"] == pytest.approx([0.10, 0.20], rel=1e-9)
    assert "hint" in payload["error"]


def test_cli_validation_error_json_and_exit_code():
    request = {"calculation": "npv", "inputs": {"cash_flows": [-100, 50]}}
    proc = run_cli("--input", json.dumps(request))
    assert proc.returncode == 1
    payload = json.loads(proc.stdout)
    assert payload["ok"] is False
    assert payload["error"]["type"] == "input_validation_error"
    assert payload["error"]["details"]["missing"] == ["rate"]


def test_cli_usage_errors():
    proc = run_cli("--input", "{not json")
    assert proc.returncode == 2
    assert json.loads(proc.stdout)["error"]["type"] == "usage_error"

    proc = run_cli("--input", json.dumps({"calculation": "npv"}))
    assert proc.returncode == 2
    assert "inputs" in json.loads(proc.stdout)["error"]["message"]

    proc = run_cli("--describe", "nope")
    assert proc.returncode == 1
    assert json.loads(proc.stdout)["error"]["type"] == "input_validation_error"
