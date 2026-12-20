"""Session fixtures for the Financial Research Assistant test suite."""
from __future__ import annotations

import copy

import pytest

from fra_helpers import (  # noqa: F401  (also configures sys.path)
    EXAMPLES,
    ROOT,
    base_payload,
    company_analysis_plan,
    comparison_plan,
    comprehensive_plan,
    full_market_data,
    historical_plan,
    two_payloads,
)

from financial_research_assistant import FinancialResearchAssistant


@pytest.fixture(scope="session")
def assistant() -> FinancialResearchAssistant:
    return FinancialResearchAssistant()


@pytest.fixture(scope="session")
def payloads() -> tuple[dict, dict]:
    return two_payloads()


@pytest.fixture(scope="session")
def comprehensive_result(assistant, payloads):
    return assistant.execute(comprehensive_plan(), base_dir=EXAMPLES)
