"""Normalization tests: tickers, currencies, FX records and period alignment."""
from __future__ import annotations

import datetime as dt

import pytest

from stock_comparison.models import InputValidationError
from stock_comparison.normalization import currency, periods, ticker


# ---------------------------------------------------------------------------
# Tickers
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "raw, market, expected, expected_market",
    [
        ("aapl", None, "AAPL", "US"),
        (" MSFT ", None, "MSFT", "US"),
        ("BRK.B", None, "BRK.B", "US"),
        ("BRK-B", None, "BRK-B", "US"),
        ("AAPL.US", None, "AAPL", "US"),
        ("0700.HK", None, "0700.HK", "HK"),
        ("700.HK", None, "0700.HK", "HK"),
        ("00700.HK", None, "0700.HK", "HK"),
        ("1810.HK", None, "1810.HK", "HK"),
        ("9988.hk", None, "9988.HK", "HK"),
        ("700", "HK", "0700.HK", "HK"),
        ("0700", "HKEX", "0700.HK", "HK"),
    ],
)
def test_ticker_normalization(raw, market, expected, expected_market):
    info = ticker.normalize_ticker(raw, market)
    assert info["normalized"] == expected
    assert info["market"] == expected_market
    assert info["original"] == raw.strip()


def test_ticker_ambiguous_numeric_rejected():
    with pytest.raises(InputValidationError) as excinfo:
        ticker.normalize_ticker("0700")
    assert excinfo.value.code == "ambiguous_ticker"


def test_ticker_invalid_and_conflicts():
    with pytest.raises(InputValidationError) as excinfo:
        ticker.normalize_ticker("")
    assert excinfo.value.code == "invalid_ticker"

    with pytest.raises(InputValidationError) as code_exc:
        ticker.normalize_ticker("ABC.HK")
    assert code_exc.value.code == "invalid_ticker"

    with pytest.raises(InputValidationError) as conflict:
        ticker.normalize_ticker("0700.HK", "US")
    assert conflict.value.code == "ticker_market_conflict"

    with pytest.raises(InputValidationError) as market_exc:
        ticker.normalize_ticker("AAPL", "HK")
    assert market_exc.value.code == "invalid_ticker"

    with pytest.raises(InputValidationError) as unsupported:
        ticker.normalize_ticker("AAPL", "LSE")
    assert unsupported.value.code == "unsupported_market"


def test_normalize_companies_requires_two_unique_companies():
    with pytest.raises(InputValidationError) as excinfo:
        ticker.normalize_companies(["AAPL"])
    assert excinfo.value.code == "insufficient_companies"

    with pytest.raises(InputValidationError) as dup:
        ticker.normalize_companies(["700.HK", "0700.HK"])
    assert dup.value.code == "duplicate_company"

    specs = ticker.normalize_companies([
        "aapl",
        {"ticker": "700.HK", "name": "Demo HK"},
    ])
    assert [spec["ticker"] for spec in specs] == ["AAPL", "0700.HK"]
    assert specs[0]["original_ticker"] == "aapl"
    assert specs[1]["name"] == "Demo HK"
    assert specs[1]["market"] == "HK"


# ---------------------------------------------------------------------------
# Currencies and FX
# ---------------------------------------------------------------------------

def test_currency_normalization_and_aliases():
    assert currency.normalize_currency("usd") == "USD"
    assert currency.normalize_currency("RMB") == "CNY"
    assert currency.normalize_currency("HK$") == "HKD"
    assert currency.normalize_currency("人民币") == "CNY"
    with pytest.raises(InputValidationError) as unsupported:
        currency.normalize_currency("EUR")
    assert unsupported.value.code == "unsupported_currency"
    with pytest.raises(InputValidationError) as missing:
        currency.normalize_currency("")
    assert missing.value.code == "missing_currency"


def test_fx_record_validation_and_direction():
    records = currency.normalize_fx_rates([{
        "source_currency": "HKD", "target_currency": "USD", "rate": 0.128,
        "rate_date": "2025-12-31", "source": "user supplied",
    }])
    assert records[0]["direction"] == "source_to_target"
    assert records[0]["direction_label"] == "1 HKD = 0.128 USD"
    assert records[0]["rate_date"] == "2025-12-31"

    for bad in (
        {"source_currency": "HKD", "target_currency": "USD", "rate": 0, "rate_date": "2025-12-31", "source": "x"},
        {"source_currency": "HKD", "target_currency": "USD", "rate": 0.128, "source": "x"},
        {"source_currency": "HKD", "target_currency": "USD", "rate": 0.128, "rate_date": "2025-12-31"},
        {"source_currency": "USD", "target_currency": "USD", "rate": 1.0, "rate_date": "2025-12-31", "source": "x"},
    ):
        with pytest.raises(InputValidationError):
            currency.normalize_fx_rates([bad])


def test_fx_conflicting_and_duplicate_records():
    duplicates = currency.normalize_fx_rates([
        {"source_currency": "HKD", "target_currency": "USD", "rate": 0.128, "rate_date": "2025-12-31", "source": "a"},
        {"source_currency": "HKD", "target_currency": "USD", "rate": 0.128, "rate_date": "2025-12-31", "source": "b"},
    ])
    assert len(duplicates) == 1

    with pytest.raises(InputValidationError) as conflict:
        currency.normalize_fx_rates([
            {"source_currency": "HKD", "target_currency": "USD", "rate": 0.128, "rate_date": "2025-12-31", "source": "a"},
            {"source_currency": "HKD", "target_currency": "USD", "rate": 0.129, "rate_date": "2025-12-31", "source": "b"},
        ])
    assert conflict.value.code == "conflicting_fx_rates"


def test_fx_selection_latest_and_as_of():
    records = currency.normalize_fx_rates([
        {"source_currency": "HKD", "target_currency": "USD", "rate": 0.13, "rate_date": "2025-06-30", "source": "earlier"},
        {"source_currency": "HKD", "target_currency": "USD", "rate": 0.128, "rate_date": "2025-12-31", "source": "later"},
    ])
    latest = currency.find_fx_rate(records, "HKD", "USD")
    assert latest["rate"] == 0.128
    as_of = currency.find_fx_rate(records, "HKD", "USD", as_of="2025-07-01")
    assert as_of["rate"] == 0.13
    assert currency.find_fx_rate(records, "HKD", "USD", as_of="2025-01-01") is None
    assert currency.find_fx_rate(records, "USD", "HKD") is None  # inverse is never derived


def test_convert_amount_identity_missing_and_direction():
    records = currency.normalize_fx_rates([{
        "source_currency": "HKD", "target_currency": "USD", "rate": 0.128,
        "rate_date": "2025-12-31", "source": "synthetic test rate",
    }])
    same = currency.convert_amount(100.0, "USD", "USD", records)
    assert same["status"] == "computed"
    assert same["value"] == 100.0
    assert same["conversion"] is None

    converted = currency.convert_amount(1000.0, "HKD", "USD", records, label="revenue")
    assert converted["value"] == pytest.approx(128.0)
    conversion = converted["conversion"]
    assert conversion["source_currency"] == "HKD"
    assert conversion["target_currency"] == "USD"
    assert conversion["rate"] == 0.128
    assert conversion["rate_date"] == "2025-12-31"
    assert conversion["rate_source"] == "synthetic test rate"
    assert conversion["direction"] == "source_to_target"

    missing = currency.convert_amount(1000.0, "CNY", "USD", records)
    assert missing["status"] == "skipped"
    assert "Missing FX rate" in missing["reason"]
    assert missing["value"] is None


# ---------------------------------------------------------------------------
# Periods
# ---------------------------------------------------------------------------

def _periods(years, fiscal_end="12-31", period_type="annual"):
    return [
        {
            "id": f"FY{year}", "fiscal_year": year, "period_type": period_type,
            "end_date": f"{year}-{fiscal_end}",
        }
        for year in years
    ]


def test_align_period_selects_latest_common():
    alignment = periods.align_period({
        "AAA": _periods([2026, 2025, 2024]),
        "BBB": _periods([2025, 2024, 2023]),
    })
    assert alignment["status"] == "aligned"
    assert alignment["period"] == "FY2025"
    assert alignment["fiscal_year_end_aligned"] is True
    assert alignment["note"] is None


def test_align_period_requested_missing_company_not_aligned():
    alignment = periods.align_period({
        "AAA": _periods([2025, 2024]),
        "BBB": _periods([2024]),
    }, "FY2025")
    assert alignment["status"] == "not_aligned"
    assert alignment["period"] == "FY2025"
    assert alignment["missing_companies"] == ["BBB"]
    assert "unavailable for" in alignment["reason"]


def test_align_period_no_common_period():
    alignment = periods.align_period({
        "AAA": _periods([2025, 2024]),
        "BBB": _periods([2023, 2022]),
    })
    assert alignment["status"] == "not_aligned"
    assert alignment["period"] is None
    assert "No common reporting period" in alignment["reason"]
    assert alignment["companies"]["AAA"]["id"] == "FY2025"
    assert alignment["companies"]["BBB"]["id"] == "FY2023"


def test_align_period_unknown_requested_period_raises():
    with pytest.raises(InputValidationError) as excinfo:
        periods.align_period({"AAA": _periods([2025]), "BBB": _periods([2025])}, "FY2099")
    assert excinfo.value.code == "period_unknown"


def test_align_period_fiscal_year_end_difference_is_flagged():
    alignment = periods.align_period({
        "AAA": _periods([2025, 2024], "12-31"),
        "BBB": _periods([2025, 2024], "09-30"),
    })
    assert alignment["status"] == "aligned"
    assert alignment["period"] == "FY2025"
    assert alignment["fiscal_year_end_aligned"] is False
    assert "Fiscal year ends differ" in alignment["note"]


def test_parse_date_formats():
    assert periods.parse_date("2025-01-02") == dt.date(2025, 1, 2)
    assert periods.parse_date("2025/01/02") == dt.date(2025, 1, 2)
    assert periods.parse_date("20250102") == dt.date(2025, 1, 2)
    assert periods.parse_date(dt.date(2025, 3, 4)) == dt.date(2025, 3, 4)
    with pytest.raises(InputValidationError) as excinfo:
        periods.parse_date("02-01-2025")
    assert excinfo.value.code == "invalid_date"
    with pytest.raises(InputValidationError):
        periods.parse_date(None)
