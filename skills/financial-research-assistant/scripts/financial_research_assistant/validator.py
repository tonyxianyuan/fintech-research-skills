"""Centralized result validation and deterministic report verification.

The validator checks JSON safety, evidence record integrity, finding-to-evidence
referential integrity, comparative evidence coverage, incomplete-evidence rules,
structured value matching and data-quality disclosure.
"""
from __future__ import annotations

import math
import re
from typing import Any

from .models import (
    EXECUTION_STATUSES,
    FINDING_STATUSES,
    FINDING_TYPES,
    METRIC_STATUSES,
    QUANTITATIVE_FINDING_TYPES,
    ResultValidationError,
    is_finite_number,
)

_EVIDENCE_ID_RE = re.compile(r"^EV\d{3,}$")
_FINDING_ID_RE = re.compile(r"^F\d{3,}$")

_EVIDENCE_REQUIRED_KEYS = (
    "evidence_id",
    "type",
    "metric",
    "status",
    "value",
    "source",
)
_FINDING_REQUIRED_KEYS = (
    "finding_id",
    "type",
    "status",
    "statement",
    "companies",
    "evidence_ids",
)


def find_json_issues(value: Any, path: str = "result") -> list[dict[str, Any]]:
    """Return every JSON-safety issue (non-finite numbers, non-string keys, unsupported types)."""
    issues: list[dict[str, Any]] = []
    if value is None or isinstance(value, (str, bool)):
        return issues
    if isinstance(value, (int, float)):
        if not math.isfinite(float(value)):
            issues.append({"path": path, "message": f"Non-finite number at {path}: {value!r}."})
        return issues
    if isinstance(value, list):
        for index, item in enumerate(value):
            issues.extend(find_json_issues(item, f"{path}[{index}]"))
        return issues
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                issues.append({
                    "path": path,
                    "message": f"Non-string object key at {path}: {type(key).__name__}.",
                })
                continue
            issues.extend(find_json_issues(item, f"{path}.{key}"))
        return issues
    issues.append({
        "path": path,
        "message": f"Unsupported JSON value type at {path}: {type(value).__name__}.",
    })
    return issues


def assert_json_safe(value: Any, path: str = "result") -> None:
    """Raise ResultValidationError when ``value`` is not strictly JSON-safe."""
    issues = find_json_issues(value, path)
    if issues:
        raise ResultValidationError(
            f"Value at '{issues[0]['path']}' is not JSON-safe: {issues[0]['message']}",
            code="non_json_safe",
            details={"issues": issues[:20]},
        )


def _find_issue(errors: list[dict[str, Any]], code: str, message: str, details: dict[str, Any] | None = None) -> None:
    errors.append({"code": code, "message": message, "details": details or {}})


def _numbers_match(reference: float, evidence_value: float) -> bool:
    tolerance = 1e-9 * max(1.0, abs(float(evidence_value)))
    return abs(float(reference) - float(evidence_value)) <= tolerance


def _validate_reference(
    ref: Any,
    *,
    finding_id: str,
    listed_evidence_ids: list[str],
    evidence_map: dict[str, dict[str, Any]],
    errors: list[dict[str, Any]],
) -> None:
    if not isinstance(ref, dict):
        _find_issue(errors, "invalid_finding_reference", f"Finding '{finding_id}' has a non-object reference.", {"finding_id": finding_id})
        return
    evidence_id = ref.get("evidence_id")
    if not isinstance(evidence_id, str) or evidence_id not in listed_evidence_ids:
        _find_issue(
            errors,
            "reference_not_listed_in_finding",
            f"Finding '{finding_id}' reference '{evidence_id}' is not listed in its evidence_ids.",
            {"finding_id": finding_id, "evidence_id": evidence_id},
        )
        return
    evidence = evidence_map.get(evidence_id)
    if evidence is None:
        _find_issue(
            errors,
            "unknown_evidence_reference",
            f"Finding '{finding_id}' references unknown evidence '{evidence_id}'.",
            {"finding_id": finding_id, "evidence_id": evidence_id},
        )
        return
    if "value" not in ref or not is_finite_number(ref.get("value")):
        _find_issue(
            errors,
            "invalid_reference_value",
            f"Finding '{finding_id}' reference to '{evidence_id}' requires a finite numeric value.",
            {"finding_id": finding_id, "evidence_id": evidence_id},
        )
    else:
        evidence_value = evidence.get("value")
        if evidence.get("status") != "computed" or not is_finite_number(evidence_value):
            _find_issue(
                errors,
                "reference_to_noncomputed_evidence",
                f"Finding '{finding_id}' attaches a quantitative value to non-computed evidence '{evidence_id}'.",
                {"finding_id": finding_id, "evidence_id": evidence_id, "status": evidence.get("status")},
            )
        elif not _numbers_match(ref["value"], evidence_value):
            _find_issue(
                errors,
                "reference_value_mismatch",
                f"Finding '{finding_id}' reference value does not match evidence '{evidence_id}'.",
                {
                    "finding_id": finding_id,
                    "evidence_id": evidence_id,
                    "reference_value": ref.get("value"),
                    "evidence_value": evidence_value,
                },
            )
    ref_company = ref.get("company")
    if evidence.get("company") is not None and ref_company != evidence.get("company"):
        _find_issue(
            errors,
            "reference_company_mismatch",
            f"Finding '{finding_id}' reference company does not match evidence '{evidence_id}'.",
            {"finding_id": finding_id, "evidence_id": evidence_id, "reference_company": ref_company, "evidence_company": evidence.get("company")},
        )
    if ref_company is not None and evidence.get("company") is None:
        _find_issue(
            errors,
            "reference_company_mismatch",
            f"Finding '{finding_id}' reference specifies a company for company-less evidence '{evidence_id}'.",
            {"finding_id": finding_id, "evidence_id": evidence_id, "reference_company": ref_company},
        )
    ref_metric = ref.get("metric")
    if ref_metric is not None and ref_metric != evidence.get("metric"):
        _find_issue(
            errors,
            "reference_metric_mismatch",
            f"Finding '{finding_id}' reference metric does not match evidence '{evidence_id}'.",
            {"finding_id": finding_id, "evidence_id": evidence_id, "reference_metric": ref_metric, "evidence_metric": evidence.get("metric")},
        )
    ref_period = ref.get("period")
    if ref_period is not None and ref_period != evidence.get("period"):
        _find_issue(
            errors,
            "reference_period_mismatch",
            f"Finding '{finding_id}' reference period does not match evidence '{evidence_id}'.",
            {"finding_id": finding_id, "evidence_id": evidence_id, "reference_period": ref_period, "evidence_period": evidence.get("period")},
        )


def verify_result(result: Any) -> dict[str, Any]:
    """Verify a structured research result and return a deterministic report."""
    errors: list[dict[str, Any]] = []
    if not isinstance(result, dict):
        _find_issue(errors, "invalid_result", "Research result must be a JSON object.")
        return {
            "valid": False,
            "errors": errors,
            "summary": {"evidence_count": 0, "finding_count": 0},
        }

    for item in find_json_issues(result, path="result"):
        _find_issue(errors, "non_json_safe", item["message"], {"path": item["path"]})

    status = result.get("status")
    if status not in EXECUTION_STATUSES:
        _find_issue(
            errors,
            "invalid_execution_status",
            f"Unsupported research result status: {status!r}.",
            {"status": status},
        )

    evidence_list = result.get("evidence")
    if not isinstance(evidence_list, list):
        _find_issue(errors, "invalid_evidence_list", "Result 'evidence' must be a list.")
        evidence_list = []
    findings_list = result.get("findings")
    if not isinstance(findings_list, list):
        _find_issue(errors, "invalid_findings_list", "Result 'findings' must be a list.")
        findings_list = []

    evidence_map: dict[str, dict[str, Any]] = {}
    evidence_status_counts: dict[str, int] = {}
    for index, record in enumerate(evidence_list):
        prefix = f"evidence[{index}]"
        if not isinstance(record, dict):
            _find_issue(errors, "invalid_evidence_record", f"{prefix} must be an object.")
            continue
        missing = [key for key in _EVIDENCE_REQUIRED_KEYS if key not in record]
        if missing:
            _find_issue(
                errors,
                "missing_evidence_fields",
                f"{prefix} is missing required field(s): {', '.join(missing)}.",
                {"index": index, "missing": missing},
            )
        evidence_id = record.get("evidence_id")
        if not isinstance(evidence_id, str) or not _EVIDENCE_ID_RE.match(evidence_id):
            _find_issue(
                errors,
                "invalid_evidence_id",
                f"{prefix} has invalid evidence_id {evidence_id!r}; expected EV### format.",
                {"index": index, "evidence_id": evidence_id},
            )
        elif evidence_id in evidence_map:
            _find_issue(
                errors,
                "duplicate_evidence_id",
                f"Duplicate evidence_id '{evidence_id}'.",
                {"index": index, "evidence_id": evidence_id},
            )
        else:
            evidence_map[evidence_id] = record

        record_status = record.get("status")
        if record_status not in METRIC_STATUSES:
            _find_issue(
                errors,
                "invalid_evidence_status",
                f"{prefix} has unsupported status {record_status!r}.",
                {"index": index, "status": record_status},
            )
        else:
            evidence_status_counts[record_status] = evidence_status_counts.get(record_status, 0) + 1

        if not isinstance(record.get("type"), str) or not str(record.get("type")).strip():
            _find_issue(errors, "invalid_evidence_type", f"{prefix} requires a non-empty type.")
        if not isinstance(record.get("metric"), str) or not str(record.get("metric")).strip():
            _find_issue(errors, "invalid_evidence_metric", f"{prefix} requires a non-empty metric.")
        if not isinstance(record.get("source"), dict):
            _find_issue(errors, "invalid_evidence_source", f"{prefix} requires a source object.")
        if "sources" in record and not isinstance(record.get("sources"), list):
            _find_issue(errors, "invalid_evidence_sources", f"{prefix} 'sources' must be a list.")
        if "sources" in record and isinstance(record.get("sources"), list):
            for src_index, src in enumerate(record["sources"]):
                if not isinstance(src, dict):
                    _find_issue(
                        errors,
                        "invalid_evidence_source_record",
                        f"{prefix}.sources[{src_index}] must be an object.",
                    )

        if record_status == "computed":
            if not is_finite_number(record.get("value")):
                _find_issue(
                    errors,
                    "invalid_evidence_value",
                    f"{prefix} has status 'computed' but no finite numeric value.",
                    {"index": index, "evidence_id": evidence_id},
                )
        elif record_status in METRIC_STATUSES:
            if record.get("value") is not None:
                _find_issue(
                    errors,
                    "unexpected_evidence_value",
                    f"{prefix} has status '{record_status}' but a non-null value; provisional values belong in metadata.",
                    {"index": index, "evidence_id": evidence_id},
                )
            reason = record.get("reason")
            if not isinstance(reason, str) or not reason.strip():
                _find_issue(
                    errors,
                    "missing_evidence_reason",
                    f"{prefix} has status '{record_status}' without a reason.",
                    {"index": index, "evidence_id": evidence_id},
                )

        etype = record.get("type")
        if etype in ("financial_metric", "valuation_metric"):
            if not isinstance(record.get("period"), str) or not record.get("period", "").strip():
                _find_issue(
                    errors,
                    "missing_evidence_period",
                    f"{prefix} ({etype}) requires a non-empty reporting period.",
                    {"index": index, "evidence_id": evidence_id},
                )
            if record.get("unit") == "currency" and not record.get("currency"):
                _find_issue(
                    errors,
                    "missing_evidence_currency",
                    f"{prefix} ({etype}) is a currency amount without a currency label.",
                    {"index": index, "evidence_id": evidence_id},
                )

    findings_map: dict[str, dict[str, Any]] = {}
    status_counts = {"supported": 0, "limited": 0, "hypothesis": 0}
    for index, finding in enumerate(findings_list):
        prefix = f"findings[{index}]"
        if not isinstance(finding, dict):
            _find_issue(errors, "invalid_finding_record", f"{prefix} must be an object.")
            continue
        missing = [key for key in _FINDING_REQUIRED_KEYS if key not in finding]
        if missing:
            _find_issue(
                errors,
                "missing_finding_fields",
                f"{prefix} is missing required field(s): {', '.join(missing)}.",
                {"index": index, "missing": missing},
            )
        finding_id = finding.get("finding_id")
        if not isinstance(finding_id, str) or not _FINDING_ID_RE.match(finding_id):
            _find_issue(
                errors,
                "invalid_finding_id",
                f"{prefix} has invalid finding_id {finding_id!r}; expected F### format.",
                {"index": index, "finding_id": finding_id},
            )
            safe_id = str(finding_id)
        elif finding_id in findings_map:
            _find_issue(
                errors,
                "duplicate_finding_id",
                f"Duplicate finding_id '{finding_id}'.",
                {"index": index, "finding_id": finding_id},
            )
            safe_id = finding_id
        else:
            findings_map[finding_id] = finding
            safe_id = finding_id

        ftype = finding.get("type")
        fstatus = finding.get("status")
        if ftype not in FINDING_TYPES:
            _find_issue(errors, "invalid_finding_type", f"{prefix} has unsupported type {ftype!r}.", {"finding_id": safe_id})
        if fstatus not in FINDING_STATUSES:
            _find_issue(errors, "invalid_finding_status", f"{prefix} has unsupported status {fstatus!r}.", {"finding_id": safe_id})
        else:
            status_counts[fstatus] += 1
        if (ftype == "hypothesis") != (fstatus == "hypothesis"):
            _find_issue(
                errors,
                "hypothesis_labeling_mismatch",
                f"Finding '{safe_id}' must use type='hypothesis' and status='hypothesis' together.",
                {"finding_id": safe_id, "type": ftype, "status": fstatus},
            )
        statement = finding.get("statement")
        if not isinstance(statement, str) or not statement.strip():
            _find_issue(errors, "invalid_finding_statement", f"Finding '{safe_id}' requires a non-empty statement.", {"finding_id": safe_id})

        companies = finding.get("companies")
        if not isinstance(companies, list) or any(not isinstance(c, str) or not c.strip() for c in companies):
            _find_issue(
                errors,
                "invalid_finding_companies",
                f"Finding '{safe_id}' requires 'companies' to be a list of ticker strings.",
                {"finding_id": safe_id},
            )
            companies = []
        evidence_ids = finding.get("evidence_ids")
        if not isinstance(evidence_ids, list) or any(not isinstance(eid, str) for eid in evidence_ids):
            _find_issue(
                errors,
                "invalid_finding_evidence_ids",
                f"Finding '{safe_id}' requires 'evidence_ids' to be a list of strings.",
                {"finding_id": safe_id},
            )
            evidence_ids = []
        if len(set(evidence_ids)) != len(evidence_ids):
            _find_issue(errors, "duplicate_finding_evidence_ids", f"Finding '{safe_id}' lists duplicate evidence_ids.", {"finding_id": safe_id})

        resolved_references = finding.get("references", [])
        if resolved_references is None:
            resolved_references = []
        if not isinstance(resolved_references, list):
            _find_issue(
                errors,
                "invalid_finding_references",
                f"Finding '{safe_id}' 'references' must be a list.",
                {"finding_id": safe_id},
            )
            resolved_references = []

        valid_evidence: list[dict[str, Any]] = []
        for eid in evidence_ids:
            evidence = evidence_map.get(eid)
            if evidence is None:
                _find_issue(
                    errors,
                    "unknown_evidence_reference",
                    f"Finding '{safe_id}' references nonexistent evidence ID '{eid}'.",
                    {"finding_id": safe_id, "evidence_id": eid},
                )
            else:
                valid_evidence.append(evidence)

        for ref in resolved_references:
            _validate_reference(
                ref,
                finding_id=safe_id,
                listed_evidence_ids=evidence_ids,
                evidence_map=evidence_map,
                errors=errors,
            )

        if ftype in QUANTITATIVE_FINDING_TYPES:
            if not evidence_ids:
                _find_issue(
                    errors,
                    "missing_finding_evidence",
                    f"Quantitative finding '{safe_id}' must reference at least one evidence record.",
                    {"finding_id": safe_id},
                )
            if fstatus == "supported":
                if not resolved_references:
                    _find_issue(
                        errors,
                        "missing_structured_references",
                        f"Supported quantitative finding '{safe_id}' requires structured value references.",
                        {"finding_id": safe_id},
                    )
                for evidence in valid_evidence:
                    if evidence.get("status") != "computed":
                        _find_issue(
                            errors,
                            "supported_finding_uses_noncomputed_evidence",
                            f"Supported finding '{safe_id}' references evidence '{evidence.get('evidence_id')}' with status '{evidence.get('status')}'.",
                            {
                                "finding_id": safe_id,
                                "evidence_id": evidence.get("evidence_id"),
                                "status": evidence.get("status"),
                            },
                        )
            if ftype in ("comparison", "relative_strength", "risk_observation") and fstatus == "supported":
                if len(companies) < 2:
                    _find_issue(
                        errors,
                        "comparative_finding_requires_companies",
                        f"Comparative finding '{safe_id}' must name at least two companies.",
                        {"finding_id": safe_id},
                    )
                evidence_companies = {
                    evidence.get("company")
                    for evidence in valid_evidence
                    if evidence.get("company") is not None
                }
                missing_companies = [c for c in companies if c not in evidence_companies]
                if missing_companies:
                    _find_issue(
                        errors,
                        "comparative_finding_missing_company_evidence",
                        f"Comparative finding '{safe_id}' lacks evidence for: {', '.join(missing_companies)}.",
                        {"finding_id": safe_id, "missing_companies": missing_companies},
                    )
                metrics = {
                    evidence.get("metric")
                    for evidence in valid_evidence
                    if evidence.get("metric") is not None
                }
                if len(metrics) > 1:
                    _find_issue(
                        errors,
                        "comparative_finding_mismatched_metrics",
                        f"Comparative finding '{safe_id}' references multiple metrics: {sorted(str(m) for m in metrics)}.",
                        {"finding_id": safe_id, "metrics": sorted(str(m) for m in metrics)},
                    )
                finding_metric = finding.get("metric")
                if finding_metric is not None and any(m != finding_metric for m in metrics):
                    _find_issue(
                        errors,
                        "comparative_finding_metric_mismatch",
                        f"Comparative finding '{safe_id}' metric '{finding_metric}' does not match referenced evidence metrics.",
                        {"finding_id": safe_id, "metric": finding_metric, "evidence_metrics": sorted(str(m) for m in metrics)},
                    )
            if ftype == "pairwise" and fstatus == "supported":
                if len(companies) != 2:
                    _find_issue(
                        errors,
                        "pairwise_finding_requires_two_companies",
                        f"Pairwise finding '{safe_id}' must name exactly two companies.",
                        {"finding_id": safe_id},
                    )
                elif not any(
                    isinstance(evidence.get("pair"), list)
                    and set(evidence.get("pair") or []) == set(companies)
                    for evidence in valid_evidence
                ):
                    _find_issue(
                        errors,
                        "pairwise_finding_missing_pair_evidence",
                        f"Pairwise finding '{safe_id}' requires evidence labelled with the same company pair.",
                        {"finding_id": safe_id, "companies": companies},
                    )

    non_computed = [
        evidence for evidence in evidence_map.values() if evidence.get("status") != "computed"
    ]
    if non_computed and not (result.get("limitations") or result.get("warnings")):
        _find_issue(
            errors,
            "missing_data_not_disclosed",
            "Result contains non-computed evidence but no warnings or limitations disclosing data gaps.",
            {"non_computed_evidence": len(non_computed)},
        )

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "summary": {
            "status": status,
            "evidence_count": len(evidence_list),
            "evidence_status_counts": evidence_status_counts,
            "unique_evidence_ids": len(evidence_map),
            "finding_count": len(findings_list),
            "unique_finding_ids": len(findings_map),
            "finding_status_counts": status_counts,
        },
    }
