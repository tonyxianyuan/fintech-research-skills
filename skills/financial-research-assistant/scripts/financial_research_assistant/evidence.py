"""Central evidence registry and provenance helpers for the Financial Research Assistant.

Evidence records make every quantitative finding traceable to its value, unit,
reporting period, calculation method, inputs, assumptions, limitations and
source. Identifiers are deterministic and duplicate records are coalesced.
"""
from __future__ import annotations

import copy
import json
import math
from typing import Any

from .models import (
    DISPLAY_CURRENCY,
    EVIDENCE_ID_PREFIX,
    FINDING_ID_PREFIX,
    FINDING_STATUSES,
    FINDING_TYPES,
    METRIC_STATUSES,
    EvidenceError,
    is_finite_number,
)


def _json_key(payload: dict[str, Any]) -> str:
    return json.dumps(payload, sort_keys=True, ensure_ascii=True, separators=(",", ":"), default=str)


def _clean_sources(sources: Any) -> list[dict[str, Any]]:
    if not isinstance(sources, list):
        return []
    cleaned: list[dict[str, Any]] = []
    for item in sources:
        if isinstance(item, dict):
            cleaned.append(copy.deepcopy(item))
    return cleaned


def summarize_sources(
    sources: Any,
    *,
    default_type: str | None = None,
    document: str | None = None,
    input_type: str | None = None,
    file_format: str | None = None,
    sha256: str | None = None,
    source_name: str | None = None,
    observation_date: str | None = None,
) -> dict[str, Any]:
    """Build a compact, JSON-safe source summary from detailed provenance records."""
    pages: set[int] = set()
    sheets: set[str] = set()
    types: set[str] = set()
    names: set[str] = set()
    documents: set[str] = set()
    for item in _clean_sources(sources):
        page = item.get("page")
        if isinstance(page, int) and not isinstance(page, bool):
            pages.add(page)
        for extra_page in item.get("pages") or []:
            if isinstance(extra_page, int) and not isinstance(extra_page, bool):
                pages.add(extra_page)
        sheet = item.get("sheet")
        if isinstance(sheet, str) and sheet.strip():
            sheets.add(sheet.strip())
        for extra_sheet in item.get("sheets") or []:
            if isinstance(extra_sheet, str) and extra_sheet.strip():
                sheets.add(extra_sheet.strip())
        item_type = item.get("type")
        if not item_type and item.get("statement"):
            item_type = "financial_statement"
        if isinstance(item_type, str) and item_type.strip():
            types.add(item_type.strip())
        for key in ("source", "source_name"):
            value = item.get(key)
            if isinstance(value, str) and value.strip() and value.strip().lower() != "unknown":
                names.add(value.strip())
        for key in ("file_name", "document"):
            value = item.get(key)
            if isinstance(value, str) and value.strip():
                documents.add(value.strip())

    resolved_type: str | None = default_type
    if resolved_type is None:
        if len(types) == 1:
            resolved_type = next(iter(types))
        elif types:
            resolved_type = "mixed"
        else:
            resolved_type = "unknown"
    resolved_document = document
    if resolved_document is None and len(documents) == 1:
        resolved_document = next(iter(documents))
    if source_name is not None:
        resolved_name: str | None = source_name or None
    elif len(names) == 1:
        resolved_name = next(iter(names))
    elif names:
        resolved_name = ", ".join(sorted(names))
    else:
        resolved_name = None
    return {
        "type": resolved_type,
        "input_type": input_type,
        "document": resolved_document,
        "file_format": file_format,
        "sha256": sha256,
        "source_name": resolved_name,
        "pages": sorted(pages),
        "sheets": sorted(sheets),
        "source_types": sorted(types),
        "observation_date": observation_date,
    }


class EvidenceRegistry:
    """Deterministic registry of evidence records and linked research findings."""

    def __init__(self) -> None:
        self._evidence: list[dict[str, Any]] = []
        self._evidence_by_id: dict[str, dict[str, Any]] = {}
        self._evidence_index: dict[str, str] = {}
        self._findings: list[dict[str, Any]] = []
        self._findings_by_id: dict[str, dict[str, Any]] = {}
        self._findings_index: dict[str, str] = {}

    # ------------------------------------------------------------------ evidence
    def add_evidence(
        self,
        *,
        type: str,
        metric: str,
        status: str = "computed",
        company: str | None = None,
        company_name: str | None = None,
        label: str | None = None,
        value: Any = None,
        unit: str | None = None,
        display: str | None = None,
        currency: str | None = None,
        period: str | None = None,
        periods_used: list[str] | None = None,
        reason: str | None = None,
        formula: str | None = None,
        method: str | None = None,
        calculator: str | None = None,
        basis: str | None = None,
        convention: str | None = None,
        inputs: dict[str, Any] | None = None,
        input_fields: list[str] | None = None,
        assumptions: list[str] | None = None,
        limitations: list[str] | None = None,
        sources: list[dict[str, Any]] | None = None,
        source: dict[str, Any] | None = None,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Register one evidence record (or return the existing duplicate)."""
        if status not in METRIC_STATUSES:
            raise EvidenceError(
                f"Unsupported evidence status: {status!r}.",
                code="invalid_evidence_status",
                details={"status": status},
            )
        if not isinstance(metric, str) or not metric.strip():
            raise EvidenceError("Evidence metric must be a non-empty string.", code="invalid_evidence_metric")
        if not isinstance(type, str) or not type.strip():
            raise EvidenceError("Evidence type must be a non-empty string.", code="invalid_evidence_type")

        resolved_value: float | None
        resolved_reason: str | None
        if status == "computed":
            if not is_finite_number(value):
                raise EvidenceError(
                    f"Computed evidence for '{metric}' requires a finite numeric value.",
                    code="invalid_evidence_value",
                    details={"metric": metric, "value": repr(value)},
                )
            resolved_value = float(value)
            resolved_reason = None
        else:
            if value is not None and not is_finite_number(value):
                raise EvidenceError(
                    f"Non-finite provisional value supplied for '{metric}'.",
                    code="invalid_evidence_value",
                    details={"metric": metric},
                )
            resolved_value = None
            resolved_reason = str(reason).strip() if isinstance(reason, str) and reason.strip() else "Metric was not computed."
            if value is not None:
                # Preserve a provisional value only as metadata for incomplete/skipped metrics.
                extra = {**(extra or {}), "provisional_value": float(value)}

        cleaned_sources = _clean_sources(sources)
        resolved_source = copy.deepcopy(source) if isinstance(source, dict) else {
            "type": "unknown",
            "input_type": None,
            "document": None,
            "file_format": None,
            "sha256": None,
            "source_name": None,
            "pages": [],
            "sheets": [],
            "source_types": [],
            "observation_date": None,
        }
        base_record = {
            "type": str(type).strip(),
            "company": company,
            "company_name": company_name,
            "metric": str(metric).strip(),
            "label": label or str(metric).strip(),
            "value": resolved_value,
            "unit": unit,
            "display": display,
            "currency": currency,
            "period": period,
            "periods_used": [str(p) for p in (periods_used or [])],
            "status": status,
            "reason": resolved_reason,
            "formula": formula,
            "method": method or ("calculator" if calculator else "direct"),
            "calculator": calculator,
            "basis": basis,
            "convention": convention,
            "inputs": copy.deepcopy(inputs or {}),
            "input_fields": [str(f) for f in (input_fields or [])],
            "assumptions": [str(a) for a in (assumptions or [])],
            "limitations": [str(l) for l in (limitations or [])],
            "sources": cleaned_sources,
            "source": resolved_source,
        }
        extras = copy.deepcopy(extra or {})
        for key, val in extras.items():
            if key in base_record or key in ("evidence_id",):
                continue
            base_record[key] = val

        dedupe_payload = {
            "type": base_record["type"],
            "company": base_record["company"],
            "metric": base_record["metric"],
            "value": base_record["value"],
            "status": base_record["status"],
            "reason": base_record["reason"],
            "period": base_record["period"],
            "periods_used": base_record["periods_used"],
            "unit": base_record["unit"],
            "display": base_record["display"],
            "currency": base_record["currency"],
            "basis": base_record["basis"],
            "method": base_record["method"],
            "calculator": base_record["calculator"],
            "formula": base_record["formula"],
            "inputs": base_record["inputs"],
            "source": base_record["source"],
            "sources": base_record["sources"],
            "pair": base_record.get("pair"),
        }
        dedupe_key = _json_key(dedupe_payload)
        existing_id = self._evidence_index.get(dedupe_key)
        if existing_id is not None:
            return copy.deepcopy(self._evidence_by_id[existing_id])

        evidence_id = f"{EVIDENCE_ID_PREFIX}{len(self._evidence) + 1:03d}"
        record = {"evidence_id": evidence_id, **base_record}
        self._evidence.append(record)
        self._evidence_by_id[evidence_id] = record
        self._evidence_index[dedupe_key] = evidence_id
        return copy.deepcopy(record)

    def get_evidence(self, evidence_id: str) -> dict[str, Any] | None:
        record = self._evidence_by_id.get(evidence_id)
        return copy.deepcopy(record) if record is not None else None

    def find_evidence(
        self,
        *,
        company: str | None = None,
        metric: str,
        period: str | None = None,
        status: str | None = None,
    ) -> dict[str, Any] | None:
        for record in self._evidence:
            if record.get("metric") != metric:
                continue
            if company is not None and record.get("company") != company:
                continue
            if period is not None and record.get("period") != period:
                continue
            if status is not None and record.get("status") != status:
                continue
            return copy.deepcopy(record)
        return None

    def list_evidence(self) -> list[dict[str, Any]]:
        return copy.deepcopy(self._evidence)

    # ------------------------------------------------------------------ findings
    def add_finding(
        self,
        *,
        type: str,
        status: str,
        statement: str,
        companies: list[str] | None = None,
        company: str | None = None,
        metric: str | None = None,
        period: str | None = None,
        evidence_ids: list[str] | None = None,
        references: list[dict[str, Any]] | None = None,
        limitations: list[str] | None = None,
        basis: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Register one research finding linked to evidence records."""
        if type not in FINDING_TYPES:
            raise EvidenceError(f"Unsupported finding type: {type!r}.", code="invalid_finding_type")
        if status not in FINDING_STATUSES:
            raise EvidenceError(f"Unsupported finding status: {status!r}.", code="invalid_finding_status")
        if not isinstance(statement, str) or not statement.strip():
            raise EvidenceError("Finding statement must be a non-empty string.", code="invalid_finding_statement")
        if (type == "hypothesis") != (status == "hypothesis"):
            raise EvidenceError(
                "Hypothesis findings require type='hypothesis' and status='hypothesis'.",
                code="hypothesis_labeling_mismatch",
            )
        resolved_companies: list[str] = []
        for ticker in (companies if companies is not None else ([company] if company else [])):
            if ticker is not None and str(ticker) not in resolved_companies:
                resolved_companies.append(str(ticker))
        resolved_evidence_ids: list[str] = []
        for eid in (evidence_ids or []):
            if eid not in self._evidence_by_id:
                raise EvidenceError(
                    f"Finding references unknown evidence ID '{eid}'.",
                    code="unknown_evidence_reference",
                    details={"evidence_id": eid},
                )
            if eid not in resolved_evidence_ids:
                resolved_evidence_ids.append(eid)
        dedupe_payload = {
            "type": type,
            "status": status,
            "statement": statement,
            "companies": resolved_companies,
            "metric": metric,
            "period": period,
            "evidence_ids": resolved_evidence_ids,
            "references": references or [],
        }
        dedupe_key = _json_key(dedupe_payload)
        existing_id = self._findings_index.get(dedupe_key)
        if existing_id is not None:
            return copy.deepcopy(self._findings_by_id[existing_id])

        finding_id = f"{FINDING_ID_PREFIX}{len(self._findings) + 1:03d}"
        record: dict[str, Any] = {
            "finding_id": finding_id,
            "type": type,
            "status": status,
            "statement": statement.strip(),
            "companies": resolved_companies,
            "metric": metric,
            "period": period,
            "evidence_ids": resolved_evidence_ids,
            "references": copy.deepcopy(references or []),
            "limitations": [str(item) for item in (limitations or [])],
            "basis": basis,
        }
        for key, val in copy.deepcopy(extra or {}).items():
            if key not in record and key != "finding_id":
                record[key] = val
        self._findings.append(record)
        self._findings_by_id[finding_id] = record
        self._findings_index[dedupe_key] = finding_id
        return copy.deepcopy(record)

    def list_findings(self) -> list[dict[str, Any]]:
        return copy.deepcopy(self._findings)

    # ------------------------------------------------------------------ sources
    def source_summary(self) -> list[dict[str, Any]]:
        """Aggregate evidence-level source summaries into a deduplicated list."""
        aggregated: dict[str, dict[str, Any]] = {}
        order: list[str] = []
        for record in self._evidence:
            source = record.get("source") or {}
            if not isinstance(source, dict):
                continue
            key = _json_key({
                "type": source.get("type"),
                "input_type": source.get("input_type"),
                "document": source.get("document"),
                "file_format": source.get("file_format"),
                "sha256": source.get("sha256"),
                "source_name": source.get("source_name"),
            })
            if key not in aggregated:
                aggregated[key] = {
                    "type": source.get("type") or "unknown",
                    "input_type": source.get("input_type"),
                    "document": source.get("document"),
                    "file_format": source.get("file_format"),
                    "sha256": source.get("sha256"),
                    "source_name": source.get("source_name"),
                    "pages": set(),
                    "sheets": set(),
                    "used_for": set(),
                    "observation_dates": set(),
                }
                order.append(key)
            entry = aggregated[key]
            for page in source.get("pages") or []:
                if isinstance(page, int) and not isinstance(page, bool):
                    entry["pages"].add(page)
            for sheet in source.get("sheets") or []:
                if isinstance(sheet, str) and sheet.strip():
                    entry["sheets"].add(sheet.strip())
            entry["used_for"].add(record.get("type") or "evidence")
            if source.get("observation_date"):
                entry["observation_dates"].add(str(source["observation_date"]))
        summary: list[dict[str, Any]] = []
        for key in order:
            entry = aggregated[key]
            summary.append({
                "type": entry["type"],
                "input_type": entry["input_type"],
                "document": entry["document"],
                "file_format": entry["file_format"],
                "sha256": entry["sha256"],
                "source_name": entry["source_name"],
                "pages": sorted(entry["pages"]),
                "sheets": sorted(entry["sheets"]),
                "observation_dates": sorted(entry["observation_dates"]),
                "used_for": sorted(entry["used_for"]),
            })
        return summary
