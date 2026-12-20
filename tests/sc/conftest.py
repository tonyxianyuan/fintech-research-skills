"""Session fixtures for the Stock Comparison test suite."""
from __future__ import annotations

import pytest

from sc_helpers import ROOT, EXAMPLES, base_payload, make_snapshot, price_rows  # noqa: F401  (also sets sys.path)

from stock_comparison import StockComparator


@pytest.fixture(scope="session")
def comparator() -> StockComparator:
    return StockComparator()


@pytest.fixture(scope="session")
def payload_aaa() -> dict:
    return base_payload(company_name="Alpha Test Inc.")


@pytest.fixture(scope="session")
def payload_bbb() -> dict:
    return base_payload(
        company_name="Beta Test Inc.",
        revenue=1500.0, operating_income=260.0, net_income=190.0, eps=1.9,
        assets=1600.0, equity=800.0, debt=520.0, cash=420.0, ocf=240.0, capex=70.0, da=55.0,
    )


@pytest.fixture
def snapshot_aaa() -> dict:
    return make_snapshot()


@pytest.fixture
def prices_aaa() -> list[dict]:
    return price_rows("AAA")
