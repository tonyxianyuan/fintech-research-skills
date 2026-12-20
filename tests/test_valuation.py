"""Tests for investment valuation calculations."""
from __future__ import annotations

import pytest

from financial_calculator import (
    InputValidationError,
    UndefinedCalculationError,
    dcf,
    ddm,
    gordon_growth,
    terminal_value,
)

REL = 1e-12


def test_gordon_growth_textbook(envelope_check):
    result = envelope_check(gordon_growth(3.0, 0.10, 0.05), "gordon_growth")
    assert result["result"]["value_per_share"] == pytest.approx(60.0, rel=REL)
    assert result["units"]["value_per_share"] == "currency per share"


def test_gordon_growth_requires_return_above_growth():
    with pytest.raises(UndefinedCalculationError):
        gordon_growth(3.0, 0.05, 0.05)
    with pytest.raises(UndefinedCalculationError):
        gordon_growth(3.0, 0.04, 0.05)


def test_gordon_growth_zero_dividend_and_validation():
    assert gordon_growth(0.0, 0.10, 0.05)["result"]["value_per_share"] == 0.0
    with pytest.raises(InputValidationError):
        gordon_growth(-1.0, 0.10, 0.05)
    with pytest.raises(InputValidationError):
        gordon_growth(3.0, -1.5, 0.05)


def test_terminal_value_gordon(envelope_check):
    result = envelope_check(
        terminal_value(100, 0.10, method="gordon", growth_rate=0.03), "terminal_value"
    )
    expected = 100 * 1.03 / 0.07
    assert result["result"]["terminal_value"] == pytest.approx(expected, rel=REL)
    assert result["result"]["terminal_value"] == pytest.approx(1471.4285714285713, rel=1e-10)
    assert result["result"]["next_period_cash_flow"] == pytest.approx(103.0, rel=REL)


def test_terminal_value_exit_multiple():
    result = terminal_value(100, 0.10, method="exit_multiple", exit_multiple=8.0, metric=200.0)
    assert result["result"]["terminal_value"] == pytest.approx(1600.0, rel=REL)
    assert "next_period_cash_flow" not in result["result"]


def test_terminal_value_validation():
    with pytest.raises(InputValidationError):
        terminal_value(100, 0.10, method="gordon")
    with pytest.raises(InputValidationError):
        terminal_value(100, 0.10, method="gordon", growth_rate=0.03, exit_multiple=8.0)
    with pytest.raises(InputValidationError):
        terminal_value(100, 0.10, method="exit_multiple", exit_multiple=8.0)
    with pytest.raises(InputValidationError):
        terminal_value(100, 0.10, method="exit_multiple", metric=200.0)
    with pytest.raises(InputValidationError):
        terminal_value(100, 0.10, method="exit_multiple", exit_multiple=-1.0, metric=200.0)
    with pytest.raises(InputValidationError):
        terminal_value(100, 0.10, method="magic", growth_rate=0.03)
    with pytest.raises(UndefinedCalculationError):
        terminal_value(100, 0.05, method="gordon", growth_rate=0.05)


def test_dcf_gordon_reference(envelope_check):
    flows = [100, 110, 121]
    r = 0.10
    g = 0.03
    result = envelope_check(dcf(flows, r, terminal_growth_rate=g), "dcf")

    pv_explicit = sum(cf / (1 + r) ** t for t, cf in enumerate(flows, start=1))
    tv = flows[-1] * (1 + g) / (r - g)
    pv_tv = tv / (1 + r) ** len(flows)
    assert result["result"]["pv_explicit_cash_flows"] == pytest.approx(pv_explicit, rel=REL)
    assert result["result"]["terminal_value"] == pytest.approx(tv, rel=REL)
    assert result["result"]["pv_terminal_value"] == pytest.approx(pv_tv, rel=REL)
    assert result["result"]["enterprise_value"] == pytest.approx(pv_explicit + pv_tv, rel=REL)
    assert result["result"]["equity_value"] == pytest.approx(pv_explicit + pv_tv, rel=REL)
    assert result["result"]["terminal_method"] == "gordon"
    assert "value_per_share" not in result["result"]
    # Textbook-style values
    assert result["result"]["pv_explicit_cash_flows"] == pytest.approx(272.72727272727275, rel=1e-10)
    assert result["result"]["enterprise_value"] == pytest.approx(1610.38961038961, rel=1e-9)


def test_dcf_exit_multiple_with_net_debt_and_shares():
    flows = [100, 110, 121]
    r = 0.10
    result = dcf(
        flows,
        r,
        exit_multiple=8.0,
        terminal_metric=200.0,
        net_debt=200.0,
        shares_outstanding=100.0,
    )
    pv_explicit = sum(cf / (1 + r) ** t for t, cf in enumerate(flows, start=1))
    pv_tv = 1600.0 / 1.1 ** 3
    ev = pv_explicit + pv_tv
    assert result["result"]["enterprise_value"] == pytest.approx(ev, rel=REL)
    assert result["result"]["equity_value"] == pytest.approx(ev - 200.0, rel=REL)
    assert result["result"]["value_per_share"] == pytest.approx((ev - 200.0) / 100.0, rel=REL)
    assert result["result"]["terminal_method"] == "exit_multiple"


def test_dcf_negative_net_debt_adds_cash():
    result = dcf([100], 0.10, terminal_growth_rate=0.0, net_debt=-50.0)
    assert result["result"]["equity_value"] == pytest.approx(result["result"]["enterprise_value"] + 50.0, rel=REL)


def test_dcf_validation():
    with pytest.raises(InputValidationError):
        dcf([100, 110], 0.10)  # no terminal method
    with pytest.raises(InputValidationError):
        dcf([100], 0.10, terminal_growth_rate=0.02, exit_multiple=8.0, terminal_metric=100.0)
    with pytest.raises(InputValidationError):
        dcf([100], 0.10, exit_multiple=8.0)
    with pytest.raises(InputValidationError):
        dcf([], 0.10, terminal_growth_rate=0.02)
    with pytest.raises(UndefinedCalculationError):
        dcf([100], 0.05, terminal_growth_rate=0.05)
    with pytest.raises(InputValidationError):
        dcf([100], 0.10, terminal_growth_rate=0.02, shares_outstanding=0)
    with pytest.raises(InputValidationError):
        dcf([100], -1.0, terminal_growth_rate=0.02)


def test_ddm_two_stage_reference(envelope_check):
    dividends = [1.0, 1.1]
    r = 0.10
    g = 0.04
    result = envelope_check(ddm(dividends, r, g), "ddm")
    pv_explicit = 1.0 / 1.1 + 1.1 / 1.21
    tv = 1.1 * 1.04 / 0.06
    pv_tv = tv / 1.21
    assert result["result"]["pv_explicit_dividends"] == pytest.approx(pv_explicit, rel=REL)
    assert result["result"]["terminal_value"] == pytest.approx(tv, rel=REL)
    assert result["result"]["pv_terminal_value"] == pytest.approx(pv_tv, rel=REL)
    assert result["result"]["value_per_share"] == pytest.approx(pv_explicit + pv_tv, rel=REL)
    assert result["result"]["value_per_share"] == pytest.approx(17.575757575757574, rel=1e-10)


def test_ddm_single_stage_matches_gordon():
    ddm_value = ddm([3.0], 0.10, 0.05)["result"]["value_per_share"]
    gordon_value = gordon_growth(3.0, 0.10, 0.05)["result"]["value_per_share"]
    assert ddm_value == pytest.approx(gordon_value, rel=1e-12)


def test_ddm_validation():
    with pytest.raises(UndefinedCalculationError):
        ddm([1.0], 0.05, 0.05)
    with pytest.raises(InputValidationError):
        ddm([], 0.10, 0.04)
    with pytest.raises(InputValidationError):
        ddm([1.0, -0.5], 0.10, 0.04)
    with pytest.raises(InputValidationError):
        ddm([1.0], -1.5, 0.04)


def test_dcf_mid_year_convention_reference():
    flows = [100, 110, 121]
    r, g = 0.10, 0.03
    result = dcf(flows, r, terminal_growth_rate=g, mid_year_convention=True)
    pv_explicit = sum(cf / (1 + r) ** (t - 0.5) for t, cf in enumerate(flows, start=1))
    tv = 121 * 1.03 / (r - g)
    pv_tv = tv / (1 + r) ** (len(flows) - 0.5)
    assert result["result"]["pv_explicit_cash_flows"] == pytest.approx(pv_explicit, rel=REL)
    assert result["result"]["pv_terminal_value"] == pytest.approx(pv_tv, rel=REL)
    assert result["result"]["enterprise_value"] == pytest.approx(pv_explicit + pv_tv, rel=REL)
    assert result["inputs"]["mid_year_convention"] is True
    assert any("Mid-year convention" in item for item in result["assumptions"])

    default = dcf(flows, r, terminal_growth_rate=g)
    assert default["inputs"]["mid_year_convention"] is False
    assert result["result"]["enterprise_value"] > default["result"]["enterprise_value"]


def test_dcf_exit_multiple_mid_year_terminal_value_discounting():
    flows = [100, 110, 121]
    r = 0.10
    result = dcf(
        flows,
        r,
        exit_multiple=8.0,
        terminal_metric=200.0,
        mid_year_convention=True,
    )
    pv_tv = 1600.0 / 1.1 ** 2.5
    assert result["result"]["pv_terminal_value"] == pytest.approx(pv_tv, rel=REL)


def test_ddm_mid_year_convention_reference():
    dividends = [1.0, 1.1]
    r, g = 0.10, 0.04
    result = ddm(dividends, r, g, mid_year_convention=True)
    pv_explicit = 1.0 / 1.1 ** 0.5 + 1.1 / 1.1 ** 1.5
    tv = 1.1 * 1.04 / (r - g)
    pv_tv = tv / 1.1 ** 1.5
    assert result["result"]["pv_explicit_dividends"] == pytest.approx(pv_explicit, rel=REL)
    assert result["result"]["pv_terminal_value"] == pytest.approx(pv_tv, rel=REL)
    assert result["result"]["value_per_share"] == pytest.approx(pv_explicit + pv_tv, rel=REL)
    assert result["inputs"]["mid_year_convention"] is True
    assert result["result"]["value_per_share"] > ddm(dividends, r, g)["result"]["value_per_share"]


def test_mid_year_convention_must_be_boolean():
    with pytest.raises(InputValidationError):
        dcf([100], 0.10, terminal_growth_rate=0.02, mid_year_convention="yes")
    with pytest.raises(InputValidationError):
        ddm([1.0], 0.10, 0.04, mid_year_convention=1)
