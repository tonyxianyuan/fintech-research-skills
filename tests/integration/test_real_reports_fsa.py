"""Golden-dataset and cross-company tests against the four real financial reports."""
from __future__ import annotations

import pytest

from conftest import FIXTURES

from financial_statement_analyzer.analysis.report_builder import build_json, build_markdown

pytestmark = pytest.mark.real_reports

COMPANIES = ("guardant", "tempus", "tencent", "xiaomi")
STATEMENTS = ("income_statement", "balance_sheet", "cash_flow")


def _scaled(golden_value: float, scale: float) -> float:
    return golden_value * scale


# ---------------------------------------------------------------------------
# Golden datasets
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("company", COMPANIES)
def test_company_metadata_matches_golden(report_results, golden, company):
    result = report_results[company]
    expected = golden[company]
    info = result["company"]
    assert info["name"] == expected["company"]
    assert info["ticker"] == expected["ticker"]
    assert info["listing_market"] == expected["listing_market"]
    assert info["accounting_standard"] == expected["accounting_standard"]
    assert info["reporting_currency"] == expected["reporting_currency"]
    assert info["reporting_unit"] == expected["reporting_unit"]
    assert info["unit_scale"] == expected["unit_scale"]
    assert info["accounting_standard_evidence"], "standard must be backed by a disclosure"
    assert info["fiscal_year_end"] == "12-31"


@pytest.mark.parametrize("company", COMPANIES)
def test_golden_financial_values_match_extraction(report_results, golden, company):
    result = report_results[company]
    expected = golden[company]
    for statement_type in STATEMENTS:
        statement = result["statements"][statement_type]
        scale = expected["unit_scale"]
        golden_fields = expected["statements"][statement_type]
        expected_periods = list(next(iter(golden_fields.values())).keys())
        assert statement["periods"] == expected_periods, f"{company}/{statement_type} periods"
        assert statement["source_pages"] == expected["source_pages"][statement_type]
        extracted_fields = statement["fields"]
        # Every extracted field is part of the manually verified golden dataset,
        # and every golden field was extracted (no extra or missing canonical fields).
        assert set(extracted_fields) == set(golden_fields), f"{company}/{statement_type} field set mismatch"
        for field_name, values in golden_fields.items():
            entry = extracted_fields[field_name]
            derived = field_name in expected["derived_fields"].get(statement_type, [])
            assert entry["status"] == ("derived" if derived else "extracted"), f"{company}/{field_name}"
            for period_id, golden_value in values.items():
                actual = entry["values"][period_id]
                if entry["unit"] == "currency per share":
                    assert actual == pytest.approx(golden_value, rel=1e-9, abs=1e-9), f"{company}/{field_name}/{period_id}"
                else:
                    assert actual == pytest.approx(_scaled(golden_value, scale), rel=1e-9, abs=1e-6), (
                        f"{company}/{field_name}/{period_id}: {actual} != {golden_value} x {scale}"
                    )
            # No extra periods beyond golden.
            assert set(entry["values"]) == set(values), f"{company}/{field_name} periods"


@pytest.mark.parametrize("company", COMPANIES)
def test_statement_period_coverage_in_document(report_results, golden, company):
    result = report_results[company]
    expected = golden[company]
    document_periods = [period["id"] for period in result["periods"]]
    assert document_periods == expected["periods"]
    for period in result["periods"]:
        assert period["end_date"] == f"{period['fiscal_year']}-12-31"
        assert period["period_type"] == "annual"
        assert period["is_calendar_year"] is True
        def _periods_for(statement_type):
            fields = expected["statements"][statement_type]
            return list(next(iter(fields.values())).keys())

        expected_statements = [
            statement_type for statement_type in STATEMENTS
            if period["id"] in _periods_for(statement_type)
        ]
        assert period["statements"] == expected_statements


@pytest.mark.parametrize("company", COMPANIES)
def test_provenance_traces_every_value_to_source(report_results, company):
    result = report_results[company]
    for statement_type in STATEMENTS:
        statement = result["statements"][statement_type]
        pages = set(statement["source_pages"])
        scale = statement["unit_scale"]
        for field_name, entry in statement["fields"].items():
            for period_id, value in entry["values"].items():
                provenance = entry["provenance"][period_id]
                assert provenance["status"] in ("extracted", "derived")
                assert provenance["sources"], f"{company}/{field_name}/{period_id} missing sources"
                for source in provenance["sources"]:
                    assert source["page"] in pages
                    assert source["raw_label"]
                    assert isinstance(source["raw_value"], str) and source["raw_value"] != ""
                    assert source["raw_unit"] == statement["reporting_unit"]
                    assert source["unit_scale"] == scale
                if entry["status"] == "derived":
                    assert provenance["status"] == "derived"
                    assert provenance["formula"]
                    assert provenance["input_fields"]
                    assert set(provenance["inputs"]) == set(provenance["input_fields"])
                    assert provenance["formula"]
                else:
                    assert provenance["mapping_method"]
                    if entry["unit"] == "currency per share":
                        assert all(source["unit_scale"] == scale for source in provenance["sources"])
                        total = sum(source["value_before_scaling"] for source in provenance["sources"])
                        assert value == pytest.approx(total, rel=1e-12, abs=1e-12)
                    else:
                        total = sum(source["value_before_scaling"] for source in provenance["sources"])
                        assert value == pytest.approx(total * scale, rel=1e-12, abs=1e-9)


@pytest.mark.parametrize("company", COMPANIES)
def test_validation_has_no_failures(report_results, company):
    result = report_results[company]
    summary = result["validation"]["summary"]
    assert summary["fail"] == 0, [c for c in result["validation"]["checks"] if c["status"] == "fail"]
    assert summary["pass"] >= 9
    for check in result["validation"]["checks"]:
        assert check["status"] in ("pass", "fail", "warning", "skipped")
        assert check["message"]
    # Balance sheet identities always pass when all three totals exist.
    bs_checks = [c for c in result["validation"]["checks"] if c["check"] == "balance_sheet_identity"]
    assert any(c["status"] == "pass" for c in bs_checks)
    for check in bs_checks:
        if check["status"] == "pass":
            assert abs(check["difference"]) <= check["tolerance"]


@pytest.mark.parametrize("company", COMPANIES)
def test_expected_missing_fields_are_reported(report_results, golden, company):
    result = report_results[company]
    expected_missing = golden[company]["expected_missing"]
    missing_by_statement: dict[str, set[str]] = {}
    for item in result["missing_data"]:
        if item["field"]:
            missing_by_statement.setdefault(item["statement"], set()).add(item["field"])
    for statement_type, fields in expected_missing.items():
        for field in fields:
            assert field in missing_by_statement.get(statement_type, set()), (
                f"{company}: expected {statement_type}.{field} to be listed as missing data"
            )
            assert field not in result["statements"][statement_type]["fields"]
    # Missing values are never zero-filled.
    for statement in result["statements"].values():
        for entry in statement["fields"].values():
            for value in entry["values"].values():
                assert value is not None


@pytest.mark.parametrize("company", COMPANIES)
def test_statement_unit_and_currency_consistency(report_results, golden, company):
    result = report_results[company]
    expected = golden[company]
    for statement_type in STATEMENTS:
        statement = result["statements"][statement_type]
        assert statement["currency"] == expected["reporting_currency"]
        assert statement["unit_scale"] == expected["unit_scale"]
        assert statement["reporting_unit"] == expected["reporting_unit"]
        assert statement["unit_evidence"]
        assert statement["currency_evidence"]


# ---------------------------------------------------------------------------
# Independently computed ratio expectations from golden values
# ---------------------------------------------------------------------------

def _g(golden_doc, statement, field, period):
    return golden_doc["statements"][statement].get(field, {}).get(period)


@pytest.mark.parametrize("company", COMPANIES)
def test_ratios_match_independent_formulas_from_golden(report_results, golden, company):
    result = report_results[company]
    expected = golden[company]
    # Ratio formulas apply to periods covered by the balance sheet; the latest
    # period has the prior balance sheet period, the earliest does not.
    ratio_periods = list(expected["statements"]["balance_sheet"]["total_assets"].keys())
    for index, period in enumerate(ratio_periods):
        prior = ratio_periods[index + 1] if index + 1 < len(ratio_periods) else None
        if prior is not None and int(prior[2:]) != int(period[2:]) - 1:
            prior = None
        ratios = result["ratios"][period]

        revenue = _g(expected, "income_statement", "revenue", period)
        cost = _g(expected, "income_statement", "cost_of_revenue", period)
        operating_income = _g(expected, "income_statement", "operating_income", period)
        net_income = _g(expected, "income_statement", "net_income", period)
        interest_expense = _g(expected, "income_statement", "interest_expense", period)

        if revenue and cost is not None:
            assert ratios["profitability"]["gross_margin"]["value"] == pytest.approx((revenue - cost) / revenue)
        if revenue and operating_income is not None:
            assert ratios["profitability"]["operating_margin"]["value"] == pytest.approx(operating_income / revenue)
        if revenue and net_income is not None:
            assert ratios["profitability"]["net_margin"]["value"] == pytest.approx(net_income / revenue)
            assert ratios["profitability"]["net_margin"]["basis"] == "consolidated"

        assets = _g(expected, "balance_sheet", "total_assets", period)
        current_assets = _g(expected, "balance_sheet", "current_assets", period)
        current_liabilities = _g(expected, "balance_sheet", "current_liabilities", period)
        inventory = _g(expected, "balance_sheet", "inventory", period)
        cash = _g(expected, "balance_sheet", "cash_and_cash_equivalents", period)
        assert ratios["liquidity"]["current_ratio"]["value"] == pytest.approx(current_assets / current_liabilities)
        assert ratios["liquidity"]["quick_ratio"]["value"] == pytest.approx((current_assets - inventory) / current_liabilities)
        assert ratios["liquidity"]["cash_ratio"]["value"] == pytest.approx(cash / current_liabilities)

        total_debt = _g(expected, "balance_sheet", "total_debt", period)
        assert ratios["solvency"]["debt_to_assets"]["value"] == pytest.approx(total_debt / assets)
        equity = _g(expected, "balance_sheet", "total_equity", period)
        if equity > 0:
            assert ratios["solvency"]["debt_to_equity"]["value"] == pytest.approx(total_debt / equity)
            assert ratios["solvency"]["equity_multiplier"]["value"] == pytest.approx(assets / equity)
            assert ratios["solvency"]["equity_multiplier"]["basis"] == "period_end"
        else:
            assert ratios["solvency"]["debt_to_equity"]["status"] == "skipped"
            assert ratios["solvency"]["equity_multiplier"]["status"] == "skipped"
        if interest_expense and interest_expense > 0:
            assert ratios["solvency"]["interest_coverage"]["value"] == pytest.approx(operating_income / interest_expense)

        scale = expected["unit_scale"]
        cfo = _g(expected, "cash_flow", "operating_cash_flow", period) * scale
        capex = _g(expected, "cash_flow", "capital_expenditure", period) * scale
        assert ratios["cash_flow"]["operating_cash_flow"]["value"] == pytest.approx(cfo)
        assert ratios["cash_flow"]["free_cash_flow"]["value"] == pytest.approx(cfo - capex)
        # Margins and conversion ratios are scale-free: divide currency units by currency units.
        assert ratios["cash_flow"]["ocf_margin"]["value"] == pytest.approx(cfo / (revenue * scale))
        assert ratios["cash_flow"]["fcf_margin"]["value"] == pytest.approx((cfo - capex) / (revenue * scale))
        if net_income > 0:
            assert ratios["cash_flow"]["cash_conversion"]["value"] == pytest.approx(cfo / (net_income * scale))
        else:
            assert ratios["cash_flow"]["cash_conversion"]["status"] == "skipped"

        if prior is None:
            # Average-balance ratios require a prior comparable balance; they
            # are skipped rather than using ending balances.
            for name in ("roa", "roe", "dupont"):
                assert ratios["profitability"][name]["status"] == "skipped", f"{company}/{period}/{name}"
            for name in ("asset_turnover", "receivables_turnover", "inventory_turnover"):
                assert ratios["efficiency"][name]["status"] == "skipped", f"{company}/{period}/{name}"
            continue

        prior_assets = _g(expected, "balance_sheet", "total_assets", prior)
        avg_assets = (assets + prior_assets) / 2.0
        assert ratios["profitability"]["roa"]["value"] == pytest.approx(net_income / avg_assets)
        assert ratios["profitability"]["roa"]["basis"] == "consolidated"
        assert ratios["profitability"]["roa"]["periods_used"] == [period, prior]

        parent_profit = _g(expected, "income_statement", "profit_attributable_to_owners", period)
        parent_equity = _g(expected, "balance_sheet", "equity_attributable_to_owners", period)
        parent_prior_equity = _g(expected, "balance_sheet", "equity_attributable_to_owners", prior)
        prior_equity = _g(expected, "balance_sheet", "total_equity", prior)
        if parent_profit is not None and parent_equity is not None and parent_prior_equity is not None:
            expected_basis = "parent_attributable"
            roe_profit = parent_profit
            avg_equity = (parent_equity + parent_prior_equity) / 2.0
        else:
            expected_basis = "consolidated"
            roe_profit = net_income
            avg_equity = (equity + prior_equity) / 2.0
        if avg_equity > 0:
            assert ratios["profitability"]["roe"]["status"] == "computed"
            assert ratios["profitability"]["roe"]["basis"] == expected_basis
            assert ratios["profitability"]["roe"]["value"] == pytest.approx(roe_profit / avg_equity)
            assert ratios["profitability"]["dupont"]["status"] == "computed"
            assert ratios["profitability"]["dupont"]["basis"] == expected_basis
            assert ratios["profitability"]["dupont"]["value"] == pytest.approx(roe_profit / avg_equity)
            components = ratios["profitability"]["dupont"]["components"]
            assert components["net_margin"]["value"] == pytest.approx(roe_profit / revenue)
            assert components["asset_turnover"]["value"] == pytest.approx(revenue / avg_assets)
            assert components["equity_multiplier"]["value"] == pytest.approx(avg_assets / avg_equity)
        else:
            assert ratios["profitability"]["roe"]["status"] == "skipped"
            assert ratios["profitability"]["dupont"]["status"] == "skipped"

        assert ratios["efficiency"]["asset_turnover"]["value"] == pytest.approx(revenue / avg_assets)
        ar = _g(expected, "balance_sheet", "accounts_receivable", period)
        prior_ar = _g(expected, "balance_sheet", "accounts_receivable", prior)
        assert ratios["efficiency"]["receivables_turnover"]["value"] == pytest.approx(
            revenue / ((ar + prior_ar) / 2.0)
        )
        prior_inventory = _g(expected, "balance_sheet", "inventory", prior)
        assert ratios["efficiency"]["inventory_turnover"]["value"] == pytest.approx(
            cost / ((inventory + prior_inventory) / 2.0)
        )


def test_guardant_negative_equity_and_loss_profile(guardant_result):
    fy2025 = guardant_result["ratios"]["FY2025"]
    assert fy2025["profitability"]["roe"]["status"] == "skipped"
    assert "positive" in fy2025["profitability"]["roe"]["reason"].lower()
    assert fy2025["profitability"]["roa"]["value"] < 0
    assert fy2025["solvency"]["debt_to_assets"]["status"] == "computed"
    assert fy2025["solvency"]["interest_coverage"]["value"] < 0
    assert fy2025["cash_flow"]["free_cash_flow"]["value"] == pytest.approx((-184760 - 48306) * 1000.0)
    assert fy2025["cash_flow"]["cash_conversion"]["status"] == "skipped"
    codes = {(item["code"], item["period"]) for item in guardant_result["observations"]}
    for code in ("net_loss", "negative_equity", "negative_operating_cash_flow", "negative_free_cash_flow", "low_interest_coverage"):
        assert (code, "FY2025") in codes
    assert ("revenue_growth", "FY2025") in codes
    # Guardant's balance sheet covers two years while flow statements cover three.
    assert guardant_result["statements"]["balance_sheet"]["periods"] == ["FY2025", "FY2024"]
    assert guardant_result["statements"]["income_statement"]["periods"] == ["FY2025", "FY2024", "FY2023"]
    assert guardant_result["validation"]["summary"]["warning"] == 1


def test_tempus_combined_eps_and_component_sums(tempus_result):
    income = tempus_result["statements"]["income_statement"]["fields"]
    assert income["basic_eps"]["values"]["FY2025"] == pytest.approx(-1.41)
    assert income["diluted_eps"]["values"]["FY2025"] == pytest.approx(-1.41)
    # Two cost of revenues lines and two R&D lines are summed as components.
    cost_sources = income["cost_of_revenue"]["provenance"]["FY2025"]["sources"]
    assert len(cost_sources) == 2
    assert income["cost_of_revenue"]["values"]["FY2025"] == pytest.approx((386102 + 87790) * 1000.0)
    rnd_sources = income["research_and_development_expenses"]["provenance"]["FY2025"]["sources"]
    assert len(rnd_sources) == 2
    assert income["research_and_development_expenses"]["values"]["FY2025"] == pytest.approx((146107 + 172924) * 1000.0)
    # Long-term debt sums four reported instruments; no short-term debt line is reported.
    debt_sources = tempus_result["statements"]["balance_sheet"]["fields"]["long_term_debt"]["provenance"]["FY2025"]["sources"]
    assert len(debt_sources) == 4
    assert tempus_result["statements"]["balance_sheet"]["fields"]["long_term_debt"]["values"]["FY2025"] == pytest.approx(
        (208672 + 100000 + 202753 + 728078) * 1000.0
    )
    assert tempus_result["ratios"]["FY2025"]["profitability"]["roe"]["value"] < 0
    codes = {(item["code"], item["period"]) for item in tempus_result["observations"]}
    assert ("working_capital_shift", "FY2025") in codes
    assert ("net_loss", "FY2025") in codes
    # Income statement repeats net loss in the comprehensive loss section; first match is kept and warned.
    assert any("net_income" in warning and "matched 2 rows" in warning for warning in tempus_result["warnings"])


def test_tencent_all_positive_profile_and_component_debt(tencent_result):
    assert tencent_result["validation"]["summary"] == {"pass": 13, "fail": 0, "warning": 0, "skipped": 0, "total": 13}
    balance = tencent_result["statements"]["balance_sheet"]["fields"]
    assert balance["short_term_debt"]["values"]["FY2025"] == pytest.approx((42618 + 10542) * 1_000_000.0)
    assert balance["long_term_debt"]["values"]["FY2025"] == pytest.approx((208369 + 126204) * 1_000_000.0)
    assert balance["total_debt"]["values"]["FY2025"] == pytest.approx((42618 + 10542 + 208369 + 126204) * 1_000_000.0)
    # Unlabeled subtotal rows under the "Revenues" / "Current assets" headers are mapped via section subtotal.
    income = tencent_result["statements"]["income_statement"]["fields"]
    assert income["revenue"]["label"] == "Revenues (subtotal)"
    assert "subtotal" in income["revenue"]["provenance"]["FY2025"]["mapping_method"]
    assert balance["current_assets"]["label"] == "Current assets (subtotal)"
    # Dividend line excludes non-controlling interests; repurchase line excludes share-award scheme purchases.
    cash = tencent_result["statements"]["cash_flow"]["fields"]
    assert cash["dividends_paid"]["values"]["FY2025"] == pytest.approx(37_535_000_000.0)
    assert cash["share_repurchases"]["values"]["FY2025"] == pytest.approx(73_312_000_000.0)
    directions = {item["direction"] for item in tencent_result["observations"]}
    assert "negative" not in directions and "watch" not in directions
    codes = {(item["code"], item["period"]) for item in tencent_result["observations"]}
    assert ("revenue_growth", "FY2025") in codes
    assert ("margin_expansion", "FY2025") in codes
    assert ("positive_free_cash_flow", "FY2025") in codes


def test_xiaomi_primary_statements_chosen_over_mda_summary(xiaomi_result):
    # An abbreviated cash flow table in MD&A (PDF pages 28-29, RMB millions) must not be used.
    assert xiaomi_result["statements"]["cash_flow"]["source_pages"] == [278, 279]
    assert xiaomi_result["statements"]["cash_flow"]["reporting_unit"] == "thousands"
    assert any("pages [28, 29]" in warning and "ignored" in warning for warning in xiaomi_result["warnings"])
    balance = xiaomi_result["statements"]["balance_sheet"]["fields"]
    # Three short-term investment lines are summed (0 + 200,000 + 29,273,546 for FY2025).
    investments = balance["short_term_investments"]
    assert len(investments["provenance"]["FY2025"]["sources"]) == 3
    assert investments["values"]["FY2025"] == pytest.approx((0 + 200000 + 29273546) * 1000.0)
    # Parenthetical investments were not polluted by the wrapped label / current assets subtotal.
    assert balance["current_assets"]["values"]["FY2025"] == pytest.approx(254_810_789_000.0)
    # Dividends paid only exist for non-controlling interests in the real statement and are excluded.
    assert "dividends_paid" not in xiaomi_result["statements"]["cash_flow"]["fields"]
    assert xiaomi_result["validation"]["summary"] == {"pass": 13, "fail": 0, "warning": 0, "skipped": 0, "total": 13}
    codes = {(item["code"], item["period"]) for item in xiaomi_result["observations"]}
    assert ("revenue_growth", "FY2025") in codes
    assert ("margin_expansion", "FY2025") in codes
    assert ("positive_free_cash_flow", "FY2025") in codes


@pytest.mark.parametrize("company", COMPANIES)
def test_narrative_sections_are_located(report_results, company):
    result = report_results[company]
    sections = {item["section"]: item for item in result["narrative_sections"]}
    for key in ("management_discussion", "notes_to_financial_statements", "segment_information"):
        assert key in sections, f"{company}: missing narrative section {key}"
        assert sections[key]["page_ranges"]
        assert sections[key]["first_heading"]
    if company in ("guardant", "tencent", "xiaomi"):
        assert "accounting_policies" in sections
    # Narrative sections never alter extracted values and are marked as context only.
    for item in sections.values():
        assert item["source"] == "pdf_pages"
        assert "excerpt" in item
    for document_text in [result["company"].get("standard_presentation_notes", [])]:
        assert document_text


@pytest.mark.parametrize("company", COMPANIES)
def test_markdown_report_has_required_sections_and_values(report_results, company):
    result = report_results[company]
    markdown = build_markdown(result)
    headings = [
        "## 1. Company Overview",
        "## 2. Financial Data Summary",
        "## 3. Profitability Analysis",
        "## 4. Liquidity Analysis",
        "## 5. Solvency and Leverage Analysis",
        "## 6. Cash Flow Analysis",
        "## 7. Historical Trend Analysis",
        "## 8. Key Financial Strengths",
        "## 9. Potential Financial Risks",
        "## 10. Data Limitations and Sources",
    ]
    for heading in headings:
        assert markdown.count(heading) == 1, f"{company}: {heading}"
    assert result["company"]["name"] in markdown
    income = result["statements"]["income_statement"]
    revenue = income["fields"]["revenue"]["values"]["FY2025"]
    formatted = f"{revenue / income['unit_scale']:,.0f}"
    assert formatted in markdown
    assert "Validation results" in markdown
    assert "Missing data" in markdown
    assert "Limitations" in markdown
    assert "n/a" in markdown  # missing fields are shown as n/a, never as zero
    assert "Financial Calculator" in markdown or "calculator" in markdown.lower()
    # Markdown generation is deterministic apart from the generated timestamp line.
    assert build_markdown(result) == markdown


@pytest.mark.parametrize("company", COMPANIES)
def test_json_output_is_serializable_and_complete(report_results, company):
    result = report_results[company]
    text = build_json(result)
    import json

    parsed = json.loads(text)
    assert parsed["schema_version"] == "1.0"
    assert parsed["status"] == "ok"
    for key in (
        "document", "company", "periods", "statements", "ratios", "trends", "observations",
        "validation", "missing_data", "narrative_sections", "warnings", "limitations",
    ):
        assert key in parsed
    assert "NaN" not in text and "Infinity" not in text
    # Ticker was passed explicitly; listing market detected from the document.
    assert parsed["company"]["ticker"] == result["company"]["ticker"]


def test_ticker_is_not_guessed_when_not_provided(analyzer):
    result = analyzer.analyze(FIXTURES / "tencent" / "annual_report.pdf")
    assert result["company"]["ticker"] is None
    assert result["company"]["listing_market"] == "HK"


def test_company_name_detection_for_each_report(report_results, golden):
    for company in COMPANIES:
        assert report_results[company]["company"]["name"] == golden[company]["company"]


def test_cross_company_consistency_of_schema(report_results):
    keys = None
    for company in COMPANIES:
        result = report_results[company]
        for statement_type in STATEMENTS:
            statement = result["statements"][statement_type]
            for field_name, entry in statement["fields"].items():
                field_keys = set(entry)
                assert {"label", "status", "kind", "unit", "values", "provenance"} <= field_keys
                if keys is None:
                    continue
                assert isinstance(entry["values"], dict)
        for period_id, categories in result["ratios"].items():
            assert set(categories) == {"profitability", "liquidity", "solvency", "cash_flow", "efficiency"}
            for category in categories.values():
                for name, entry in category.items():
                    assert entry["status"] in ("computed", "skipped")
                    assert "display" in entry
                    if entry["status"] == "skipped":
                        assert entry["reason"]
        assert result["trends"]["chronological_periods"][-1] == "FY2025"
