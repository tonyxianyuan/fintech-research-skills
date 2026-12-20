"""Evidence registry, provenance, verification mutation and licensing tests."""
from __future__ import annotations

import copy
import json

import pytest

from fra_helpers import (
    base_payload,
    company_analysis_plan,
    comparison_plan,
    comprehensive_plan,
    error_codes,
    incomplete_debt_workbook,
    two_payloads,
    verification_codes,
)

from financial_research_assistant import (
    EvidenceError,
    EvidenceRegistry,
    FinancialResearchAssistant,
    ReportVerificationError,
    build_json,
    build_markdown,
    verify_result,
)


def _minimal_source(**overrides):
    source = {
        "type": "financial_statement",
        "input_type": "file",
        "document": "sample.pdf",
        "file_format": "pdf",
        "sha256": None,
        "source_name": None,
        "pages": [10],
        "sheets": [],
        "source_types": ["financial_statement"],
        "observation_date": None,
    }
    source.update(overrides)
    return source


def test_evidence_registry_dedupes_and_validates_records():
    registry = EvidenceRegistry()
    first = registry.add_evidence(
        type="financial_metric", metric="revenue", company="AAA", company_name="Alpha",
        value=100.0, unit="currency", display="currency", currency="USD", period="FY2025",
        source=_minimal_source(), sources=[{"statement": "income_statement", "field": "revenue"}],
    )
    second = registry.add_evidence(
        type="financial_metric", metric="revenue", company="AAA", company_name="Alpha",
        value=100.0, unit="currency", display="currency", currency="USD", period="FY2025",
        source=_minimal_source(), sources=[{"statement": "income_statement", "field": "revenue"}],
    )
    assert first["evidence_id"] == "EV001"
    assert second["evidence_id"] == first["evidence_id"]
    assert len(registry.list_evidence()) == 1

    different = registry.add_evidence(
        type="financial_metric", metric="revenue", company="AAA", value=120.0,
        unit="currency", display="currency", currency="USD", period="FY2025",
        source=_minimal_source(),
    )
    assert different["evidence_id"] == "EV002"

    with pytest.raises(EvidenceError):
        registry.add_evidence(type="financial_metric", metric="bad", value=float("nan"), period="FY2025", source=_minimal_source())
    with pytest.raises(EvidenceError):
        registry.add_evidence(type="financial_metric", metric="", value=1.0, period="FY2025", source=_minimal_source())
    with pytest.raises(EvidenceError):
        registry.add_evidence(type="financial_metric", metric="x", status="mystery", value=None, source=_minimal_source())

    skipped = registry.add_evidence(
        type="financial_metric", metric="roe", company="AAA", status="skipped",
        reason="Equity is negative.", unit="ratio", display="percent", period="FY2025",
        source=_minimal_source(),
    )
    assert skipped["value"] is None and skipped["reason"] == "Equity is negative."

    with pytest.raises(EvidenceError):
        registry.add_finding(
            type="metric", status="supported", statement="x",
            companies=["AAA"], evidence_ids=["EV999"], references=[],
        )
    finding = registry.add_finding(
        type="metric", status="supported", statement="Alpha reported revenue of USD 100.00.",
        companies=["AAA"], metric="revenue", period="FY2025",
        evidence_ids=[first["evidence_id"]],
        references=[{"evidence_id": first["evidence_id"], "company": "AAA", "metric": "revenue", "value": 100.0}],
    )
    assert finding["finding_id"] == "F001"
    duplicate_finding = registry.add_finding(
        type="metric", status="supported", statement="Alpha reported revenue of USD 100.00.",
        companies=["AAA"], metric="revenue", period="FY2025",
        evidence_ids=[first["evidence_id"]],
        references=[{"evidence_id": first["evidence_id"], "company": "AAA", "metric": "revenue", "value": 100.0}],
    )
    assert duplicate_finding["finding_id"] == "F001"
    assert len(registry.list_findings()) == 1
    with pytest.raises(EvidenceError):
        registry.add_finding(
            type="hypothesis", status="supported", statement="mislabeled",
            evidence_ids=[], references=[],
        )


def test_evidence_and_findings_are_deterministic_and_traceable(assistant, payloads):
    plan = comprehensive_plan(payloads=payloads)
    first = assistant.execute(plan)
    second = assistant.execute(plan)
    assert first["evidence"] == second["evidence"]
    assert first["findings"] == second["findings"]
    assert first["completed_modules"] == second["completed_modules"]

    evidence_ids = [e["evidence_id"] for e in first["evidence"]]
    finding_ids = [f["finding_id"] for f in first["findings"]]
    assert evidence_ids == [f"EV{i:03d}" for i in range(1, len(evidence_ids) + 1)]
    assert finding_ids == [f"F{i:03d}" for i in range(1, len(finding_ids) + 1)]
    assert len(set(evidence_ids)) == len(evidence_ids)
    assert len(set(finding_ids)) == len(finding_ids)

    ev_map = {e["evidence_id"]: e for e in first["evidence"]}
    for finding in first["findings"]:
        assert finding["evidence_ids"]
        for eid in finding["evidence_ids"]:
            assert eid in ev_map
        if finding["status"] == "supported" and finding["type"] != "pairwise":
            assert finding["references"]
            for ref in finding["references"]:
                assert ref["evidence_id"] in finding["evidence_ids"]
                assert ref["value"] == pytest.approx(ev_map[ref["evidence_id"]]["value"])
    assert first["verification"]["valid"] is True
    assert first["verification"]["summary"]["evidence_count"] == len(evidence_ids)
    assert first["verification"]["summary"]["finding_count"] == len(finding_ids)


def test_statement_provenance_from_xlsx_is_preserved(assistant, tmp_path):
    workbook = incomplete_debt_workbook(tmp_path)
    plan = {
        "task_type": "company_analysis",
        "companies": [{"ticker": "AAA", "financial_report": workbook.name}],
        "analysis": {"profitability": True, "liquidity": True},
    }
    result = assistant.execute(plan, base_dir=tmp_path)
    assert result["status"] == "completed"
    assert result["verification"]["valid"] is True
    revenue = next(e for e in result["evidence"] if e["metric"] == "revenue")
    assert revenue["value"] == pytest.approx(1_000_000.0)
    assert revenue["currency"] == "USD"
    assert revenue["source"]["type"] == "financial_statement"
    assert revenue["source"]["input_type"] == "file"
    assert revenue["source"]["document"] == workbook.name
    assert "Income Statement" in revenue["source"]["sheets"]
    records = revenue["sources"]
    assert any(
        item.get("statement") == "income_statement"
        and item.get("field") == "revenue"
        and item.get("period") == "FY2025"
        and item.get("sheet") == "Income Statement"
        and item.get("raw_label") == "Revenue"
        and item.get("raw_value") == "1,000"
        and item.get("mapping_method") == "exact:revenue"
        for item in records
    )
    # Ratio provenance points to the underlying statement fields and periods used.
    roe = next(e for e in result["evidence"] if e["metric"] == "roe")
    roe_fields = {(item.get("statement"), item.get("field")) for item in roe["sources"]}
    assert ("income_statement", "net_income") in roe_fields
    assert ("balance_sheet", "total_equity") in roe_fields
    assert set(roe["periods_used"]) == {"FY2025", "FY2024"}
    # No page numbers fabricated for spreadsheet input.
    assert all(item.get("page") is None for item in roe["sources"])
    assert result["results"]["financial_analysis"]["companies"]["AAA"]["document"]["file_name"] == workbook.name


def test_calculation_evidence_contains_formula_inputs_assumptions(assistant):
    plan = {
        "task_type": "financial_calculation",
        "calculation": "wacc",
        "inputs": {
            "equity_value": 500.0, "debt_value": 300.0,
            "cost_of_equity": 0.10, "cost_of_debt": 0.06, "tax_rate": 0.25,
        },
    }
    result = assistant.execute(plan)
    assert result["status"] == "completed"
    wacc_evidence = result["evidence"][0]
    assert wacc_evidence["metric"] == "wacc"
    assert "WACC =" in wacc_evidence["formula"]
    assert wacc_evidence["unit"] == "decimal (effective annual)"
    assert wacc_evidence["inputs"]["equity_value"] == 500.0
    assert wacc_evidence["inputs"]["tax_rate"] == 0.25
    assert wacc_evidence["assumptions"]
    assert wacc_evidence["method"] == "financial_calculator.wacc"
    assert wacc_evidence["calculator"] == "wacc"
    assert wacc_evidence["source"]["source_name"] == "user_supplied_research_plan"
    finding = result["findings"][0]
    assert finding["references"][0]["evidence_id"] == wacc_evidence["evidence_id"]
    assert finding["references"][0]["value"] == pytest.approx(wacc_evidence["value"])
    assert "0.079375 (7.94%)" in finding["statement"]


def test_verify_result_detects_broken_references_and_claims(comprehensive_result):
    base = copy.deepcopy(comprehensive_result)
    assert verify_result(base)["valid"] is True

    # 1. Missing evidence referenced by a finding.
    broken = copy.deepcopy(base)
    removed_id = broken["findings"][0]["evidence_ids"][0]
    broken["evidence"] = [e for e in broken["evidence"] if e["evidence_id"] != removed_id]
    report = verify_result(broken)
    assert report["valid"] is False
    assert "unknown_evidence_reference" in {e["code"] for e in report["errors"]}

    # 2. Structured reference value does not match evidence.
    mismatch = copy.deepcopy(base)
    supported = next(
        f for f in mismatch["findings"]
        if f["status"] == "supported" and f["type"] != "pairwise" and f["references"]
    )
    supported["references"][0]["value"] = float(supported["references"][0]["value"]) + 1.0
    report = verify_result(mismatch)
    assert report["valid"] is False
    assert "reference_value_mismatch" in {e["code"] for e in report["errors"]}

    # 3. Supported finding references evidence changed to skipped/incomplete.
    noncomputed = copy.deepcopy(base)
    finding = next(
        f for f in noncomputed["findings"]
        if f["status"] == "supported" and f["type"] != "pairwise" and f["references"]
    )
    target_id = finding["references"][0]["evidence_id"]
    for record in noncomputed["evidence"]:
        if record["evidence_id"] == target_id:
            record["status"] = "incomplete"
            record["value"] = None
            record["reason"] = "Synthetic incomplete metric for verification test."
            break
    report = verify_result(noncomputed)
    codes = {e["code"] for e in report["errors"]}
    assert report["valid"] is False
    assert "supported_finding_uses_noncomputed_evidence" in codes
    assert "reference_to_noncomputed_evidence" in codes

    # 4. Duplicate evidence identifier.
    duplicate = copy.deepcopy(base)
    duplicate["evidence"].append(copy.deepcopy(duplicate["evidence"][0]))
    report = verify_result(duplicate)
    assert "duplicate_evidence_id" in {e["code"] for e in report["errors"]}

    # 5. Comparative finding missing one company's evidence.
    missing_company = copy.deepcopy(base)
    comparative = next(
        f for f in missing_company["findings"]
        if f["type"] == "comparison" and f["status"] == "supported"
    )
    comparative["companies"] = list(comparative["companies"]) + ["GHOST"]
    report = verify_result(missing_company)
    assert "comparative_finding_missing_company_evidence" in {e["code"] for e in report["errors"]}

    # 6. Comparative finding uses a mismatched metric.
    mismatched = copy.deepcopy(base)
    comparative = next(
        f for f in mismatched["findings"]
        if f["type"] == "comparison" and f["status"] == "supported" and f["metric"] != "revenue"
    )
    comparative["metric"] = "revenue"
    report = verify_result(mismatched)
    codes = {e["code"] for e in report["errors"]}
    assert "comparative_finding_metric_mismatch" in codes or "comparative_finding_mismatched_metrics" in codes

    # 7. Mislabeled hypothesis.
    hypothesis = copy.deepcopy(base)
    hypothesis["findings"].append({
        "finding_id": "F900", "type": "hypothesis", "status": "supported",
        "statement": "Synergies could improve margins.", "companies": ["AAA", "BBB"],
        "metric": None, "period": None, "evidence_ids": [], "references": [], "limitations": [], "basis": None,
    })
    report = verify_result(hypothesis)
    assert "hypothesis_labeling_mismatch" in {e["code"] for e in report["errors"]}

    # 8. Non-finite number.
    non_finite = copy.deepcopy(base)
    non_finite["evidence"][0]["value"] = float("nan")
    report = verify_result(non_finite)
    assert "non_json_safe" in {e["code"] for e in report["errors"]}

    # 9. Non-computed evidence without any limitation/warning disclosure.
    undisclosed = copy.deepcopy(base)
    for record in undisclosed["evidence"]:
        if record["status"] == "computed":
            record["status"] = "skipped"
            record["value"] = None
            record["reason"] = "Synthetic skipped metric."
            break
    undisclosed["findings"] = [
        f for f in undisclosed["findings"]
        if not any(ev.get("status") != "computed" for ev in [
            next((e for e in undisclosed["evidence"] if e["evidence_id"] == eid), {}) for eid in f["evidence_ids"]
        ])
    ]
    undisclosed["warnings"] = []
    undisclosed["limitations"] = []
    report = verify_result(undisclosed)
    assert "missing_data_not_disclosed" in {e["code"] for e in report["errors"]}


def test_report_builders_reject_invalid_results(comprehensive_result):
    invalid = copy.deepcopy(comprehensive_result)
    finding = next(f for f in invalid["findings"] if f["status"] == "supported" and f["references"])
    finding["references"][0]["value"] = float(finding["references"][0]["value"]) + 5.0
    with pytest.raises(ReportVerificationError) as excinfo:
        build_markdown(invalid)
    assert excinfo.value.code == "report_verification_failed"
    assert excinfo.value.details["errors"]
    with pytest.raises(ReportVerificationError):
        build_json(invalid)

    with pytest.raises(ReportVerificationError):
        build_markdown({"status": "completed", "evidence": "bad", "findings": []})


def test_hypotheses_are_explicit_and_rendered_separately(assistant, comprehensive_result):
    result = copy.deepcopy(comprehensive_result)
    hypothesis = {
        "finding_id": "F999",
        "type": "hypothesis",
        "status": "hypothesis",
        "statement": "Hypothesis: operating synergies could support margins, but no forecast is validated.",
        "companies": ["AAA", "BBB"],
        "metric": None,
        "period": None,
        "evidence_ids": [],
        "references": [],
        "limitations": ["Unverified interpretation; not a finding."],
        "basis": "external_commentary",
    }
    result["findings"].append(hypothesis)
    verification = verify_result(result)
    assert verification["valid"] is True
    assert verification["summary"]["finding_status_counts"]["hypothesis"] == 1
    markdown = build_markdown(result)
    assert "### Unverified hypotheses" in markdown
    assert "Hypothesis: operating synergies" in markdown
    assert "must not be read as facts" in markdown
    # Hypothesis is not counted as a supported finding in the conclusion or executive summary.
    assert "supported, 0 hypothesis" not in markdown
    assert "1 hypothesis(es)" in markdown

    mislabeled = copy.deepcopy(result)
    mislabeled["findings"][-1]["status"] = "supported"
    assert verify_result(mislabeled)["valid"] is False
    with pytest.raises(ReportVerificationError):
        build_markdown(mislabeled)


def test_licensing_metadata_unknown_stays_unknown(assistant):
    plan = company_analysis_plan()
    plan["licensing"] = [
        {"scope": "financial_report", "ticker": "AAA", "source_name": "local synthetic file"}
    ]
    result = assistant.execute(plan)
    assert result["status"] == "completed"
    assert result["verification"]["valid"] is True
    metadata = result["licensing"]["metadata"]
    assert len(metadata) == 1
    record = metadata[0]
    assert record["scope"] == "financial_report"
    assert record["ticker"] == "AAA"
    assert record["source_name"] == "local synthetic file"
    for field in ("license_name", "usage_scope", "redistribution_allowed", "commercial_use_allowed", "license_verified", "source_url"):
        assert record[field] is None
    assert record["status"] in ("provided", "unknown")
    notice = result["licensing"]["notice"]
    assert "unknown" in notice.lower()
    assert "does not" in notice.lower() or "not" in notice.lower()
    markdown = assistant.generate_report(result)
    assert "Licensing metadata" in markdown
    assert "local synthetic file" in markdown
    assert "unknown" in markdown.lower()

    # No licensing supplied: metadata empty and notice still present.
    no_license = assistant.execute(company_analysis_plan())
    assert no_license["licensing"]["metadata"] == []
    assert no_license["licensing"]["notice"] == result["licensing"]["notice"]

    # Comparison plans pass user licensing through Stock Comparison and preserve unknown fields.
    p1, p2 = two_payloads()
    comparison = comparison_plan(payloads=(p1, p2), market=None)
    comparison["licensing"] = [{"scope": "financial_report", "ticker": "AAA"}]
    comp_result = assistant.execute(comparison)
    assert comp_result["status"] == "completed"
    user_records = [
        item for item in comp_result["licensing"]["metadata"]
        if item.get("ticker") == "AAA" and item.get("scope") == "financial_report"
    ]
    assert user_records
    assert user_records[0]["license_name"] is None
    assert user_records[0]["license_verified"] is None
    assert user_records[0]["redistribution_allowed"] is None
