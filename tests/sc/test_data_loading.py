"""Tests for local CSV, XLSX and JSON loading of snapshots and price history."""
from __future__ import annotations

import json

import pytest

from sc_helpers import (
    DEFAULT_DATES,
    benchmark_rows,
    fx_rate,
    make_snapshot,
    price_rows,
    write_csv,
    write_json_file,
    write_xlsx,
)

from stock_comparison.data_loader import load_price_rows, load_snapshots
from stock_comparison.models import DataLoadError


# ---------------------------------------------------------------------------
# Snapshots
# ---------------------------------------------------------------------------

def test_snapshot_csv_loading_with_aliases(tmp_path):
    path = tmp_path / "snapshots.csv"
    path.write_text(
        "Symbol,Company,Exchange,As Of Date,Close Price,Trading Currency,Shares Issued,Class,Data Source,Timestamp\n"
        "AAA,Alpha Inc,US,2025-12-31,42.00,USD,100,common,local file,2025-12-31T21:00:00Z\n",
        encoding="utf-8",
    )
    snapshots = load_snapshots(path)
    assert len(snapshots) == 1
    snapshot = snapshots[0]
    assert snapshot["ticker_raw"] == "AAA"
    assert snapshot["company_name"] == "Alpha Inc"
    assert snapshot["market"] == "US"
    assert snapshot["observation_date"] == "2025-12-31"
    assert snapshot["price"] == 42.0
    assert snapshot["currency"] == "USD"
    assert snapshot["shares_outstanding"] == 100.0
    assert snapshot["share_class"] == "common"
    assert snapshot["source"] == "local file"
    assert snapshot["data_timestamp"] == "2025-12-31T21:00:00Z"
    assert snapshot["issues"] == []


def test_snapshot_json_wrapper_and_mapping(tmp_path):
    payload = {"rows": [make_snapshot(ticker="AAA", licensing={"license_name": "internal", "license_verified": True})]}
    path = write_json_file(tmp_path, "snapshots.json", payload)
    snapshots = load_snapshots(path)
    assert snapshots[0]["ticker_raw"] == "AAA"
    assert snapshots[0]["licensing"]["license_name"] == "internal"
    assert snapshots[0]["licensing"]["license_verified"] is True

    mapped = load_snapshots({
        "AAA": {"observation_date": "2025-12-31", "price": 42.0, "currency": "USD", "shares_outstanding": 10},
        "0700.HK": {"ticker": "700.HK", "observation_date": "2025-12-31", "price": 280.0, "currency": "HKD", "shares_outstanding": 10},
    })
    assert [item["ticker_raw"] for item in mapped] == ["AAA", "700.HK"]
    assert mapped[0]["company_name"] is None


def test_snapshot_xlsx_loading(tmp_path):
    path = tmp_path / "snapshots.xlsx"
    write_xlsx(path, {
        "Snapshots": [
            ["Ticker", "Observation Date", "Price", "Currency", "Shares Outstanding", "Source"],
            ["0700.HK", "2025-12-31", 280.0, "HKD", 100.0, "local xlsx"],
        ]
    })
    snapshots = load_snapshots(path)
    assert snapshots[0]["price"] == 280.0
    assert snapshots[0]["currency"] == "HKD"


def test_snapshot_invalid_number_is_reported_as_issue(tmp_path):
    path = tmp_path / "snapshots.csv"
    path.write_text("ticker,observation_date,price,currency,shares_outstanding\nAAA,2025-12-31,not-a-number,USD,100\n", encoding="utf-8")
    snapshots = load_snapshots(path)
    assert snapshots[0]["price"] is None
    codes = {item["code"] for item in snapshots[0]["issues"]}
    assert "invalid_number" in codes


def test_snapshot_missing_file_raises(tmp_path):
    with pytest.raises(DataLoadError) as excinfo:
        load_snapshots(tmp_path / "missing.csv")
    assert excinfo.value.code == "file_not_found"


# ---------------------------------------------------------------------------
# Price history
# ---------------------------------------------------------------------------

def test_price_csv_minimal_columns(tmp_path):
    path = tmp_path / "prices.csv"
    path.write_text(
        "Date,Ticker,Close\n"
        "2025-01-02,AAA,30.0\n"
        "2025-01-03,AAA,31.0\n",
        encoding="utf-8",
    )
    loaded = load_price_rows(path, ticker="AAA")
    assert loaded["metadata"]["status"] == "ok"
    assert loaded["metadata"]["row_count"] == 2
    assert loaded["rows"][0]["close"] == 30.0
    assert loaded["rows"][0]["currency"] is None
    assert "missing_currency" in {item["code"] for item in loaded["issues"]}


def test_price_json_wrapper_preserves_metadata(tmp_path):
    payload = {
        "source": "local json export",
        "currency": "USD",
        "adjustment_method": "split-adjusted synthetic",
        "data_timestamp": "2025-01-31T00:00:00Z",
        "licensing": {"license_name": "internal", "redistribution_allowed": False},
        "rows": price_rows("AAA", include_adjusted=True),
    }
    path = write_json_file(tmp_path, "prices.json", payload)
    loaded = load_price_rows(path, ticker="AAA")
    assert loaded["metadata"]["source"] == "local json export"
    assert loaded["metadata"]["currency"] == "USD"
    assert loaded["metadata"]["adjustment_method"] == "split-adjusted synthetic"
    assert loaded["metadata"]["data_timestamp"] == "2025-01-31T00:00:00Z"
    assert loaded["metadata"]["licensing"]["license_name"] == "internal"
    assert loaded["metadata"]["licensing"]["redistribution_allowed"] is False
    assert loaded["rows"][0]["adjusted_close"] == pytest.approx(29.8)


def test_price_xlsx_loading(tmp_path):
    path = tmp_path / "prices.xlsx"
    write_xlsx(path, {
        "Prices": [
            ["Date", "Ticker", "Close", "Currency", "Source"],
            ["2025-01-02", "AAA", 30.0, "USD", "local xlsx"],
            ["2025-01-03", "AAA", 31.0, "USD", "local xlsx"],
        ]
    })
    loaded = load_price_rows(path, ticker="AAA")
    assert loaded["metadata"]["status"] == "ok"
    assert loaded["metadata"]["file_name"] == "prices.xlsx"
    assert [row["close"] for row in loaded["rows"]] == [30.0, 31.0]
    assert loaded["metadata"]["source"] == "local xlsx"


def test_price_rows_unsorted_sorted_with_warning():
    rows = price_rows("AAA", closes=[30.0, 31.0, 32.0])[::-1]
    loaded = load_price_rows(rows, ticker="AAA")
    assert [row["date"] for row in loaded["rows"]] == DEFAULT_DATES[:3]
    assert "unsorted_rows" in {item["code"] for item in loaded["issues"]}


def test_price_duplicate_rows_identical_deduped_and_conflicting_rejected():
    base = price_rows("AAA", closes=[30.0, 31.0, 32.0])
    identical = [*base, dict(base[1])]
    loaded = load_price_rows(identical, ticker="AAA")
    assert loaded["metadata"]["status"] == "ok"
    assert loaded["metadata"]["observation_count"] == 3
    assert "duplicate_date_deduplicated" in {item["code"] for item in loaded["issues"]}

    conflicting = [*base, {**base[1], "close": 99.0}]
    loaded_bad = load_price_rows(conflicting, ticker="AAA")
    assert loaded_bad["metadata"]["status"] == "invalid_input"
    errors = [item for item in loaded_bad["issues"] if item["severity"] == "error"]
    assert any(item["code"] == "conflicting_duplicate_date" for item in errors)


def test_price_missing_close_omitted_without_forward_fill():
    rows = price_rows("AAA", closes=[30.0, 31.0, 32.0, 33.0])
    rows[1]["close"] = None
    loaded = load_price_rows(rows, ticker="AAA")
    assert loaded["metadata"]["status"] == "ok"
    assert len(loaded["rows"]) == 4
    assert loaded["rows"][1]["close"] is None
    assert "missing_price_skipped" in {item["code"] for item in loaded["issues"]}


def test_price_non_positive_and_invalid_rows_invalidate_series():
    rows = price_rows("AAA", closes=[30.0, 0.0, 32.0])
    loaded = load_price_rows(rows, ticker="AAA")
    assert loaded["metadata"]["status"] == "invalid_input"
    assert any(item["code"] == "non_positive_price" for item in loaded["issues"])
    assert len(loaded["rows"]) == 2  # invalid row excluded from stored rows

    bad_date = price_rows("AAA", closes=[30.0, 31.0])
    bad_date[0]["date"] = "not-a-date"
    loaded_date = load_price_rows(bad_date, ticker="AAA")
    assert loaded_date["metadata"]["status"] == "invalid_input"
    assert any(item["code"] == "invalid_date" for item in loaded_date["issues"])


def test_price_ticker_mismatch_and_mixed_currency_invalid():
    rows = price_rows("BBB", closes=[30.0, 31.0])
    loaded = load_price_rows(rows, ticker="AAA")
    assert loaded["metadata"]["status"] == "invalid_input"
    assert any(item["code"] == "ticker_mismatch" for item in loaded["issues"])

    mixed = price_rows("AAA", closes=[30.0, 31.0, 32.0])
    mixed[1]["currency"] = "HKD"
    loaded_mixed = load_price_rows(mixed, ticker="AAA")
    assert loaded_mixed["metadata"]["status"] == "invalid_input"
    assert any(item["code"] == "mixed_currency" for item in loaded_mixed["issues"])


def test_price_ticker_filled_from_mapping_key():
    rows = price_rows("AAA", closes=[30.0, 31.0])
    for row in rows:
        row.pop("ticker")
    loaded = load_price_rows(rows, ticker="AAA")
    assert loaded["metadata"]["status"] == "ok"
    assert loaded["metadata"]["ticker"] == "AAA"
    assert "ticker_filled" in {item["code"] for item in loaded["issues"]}


def test_benchmark_without_ticker_is_labelled_from_metadata_or_benchmark():
    rows = benchmark_rows()[0:3]
    for row in rows:
        row.pop("ticker")
    loaded = load_price_rows(rows, ticker=None)
    assert loaded["metadata"]["ticker"] == "BENCHMARK"
    assert "missing_ticker" in {item["code"] for item in loaded["issues"]}

    wrapped = {"ticker": "BMK1", "rows": rows}
    loaded_named = load_price_rows(wrapped, ticker=None)
    assert loaded_named["metadata"]["ticker"] == "BMK1"


def test_price_unsupported_format_and_empty_file(tmp_path):
    txt = tmp_path / "prices.txt"
    txt.write_text("date,ticker,close\n", encoding="utf-8")
    with pytest.raises(DataLoadError) as excinfo:
        load_price_rows(txt, ticker="AAA")
    assert excinfo.value.code == "unsupported_format"

    empty = tmp_path / "empty.csv"
    empty.write_text("", encoding="utf-8")
    with pytest.raises(DataLoadError) as empty_exc:
        load_price_rows(empty, ticker="AAA")
    assert empty_exc.value.code == "empty_input"


def test_price_json_row_validation(tmp_path):
    path = write_json_file(tmp_path, "prices.json", {"rows": [{"date": "2025-01-02", "ticker": "AAA", "close": "bad"}]})
    loaded = load_price_rows(path, ticker="AAA")
    assert loaded["metadata"]["status"] == "invalid_input"
    assert any(item["code"] == "invalid_number" for item in loaded["issues"])
