"""Normalize raw statement rows into canonical fields with full provenance.

Responsibilities:
- Map each row label to a canonical field via the context-aware registry.
- Apply explicit sign conventions (expense magnitudes positive, signed tax).
- Convert reported values to currency units using the reporting unit scale.
- Record per-period provenance (page/sheet, raw label, raw value, raw unit,
  mapping method, sign adjustment).
- Derive missing identity-based fields (gross profit, operating expenses,
  total debt, totals) only from extracted fields and label them as derived.
"""
from __future__ import annotations

from typing import Any, Callable

from ..adapters.base import StandardAdapter
from ..models import RawRow, RawStatement
from .currency import normalize_value
from .field_mapping import FIELD_SPECS, SPECS_BY_STATEMENT, match_field, normalize_label

_MAX_UNMAPPED_LABELS = 150


def _apply_sign(spec_sign: str, label: str, value: float) -> tuple[float, bool]:
    if value is None:
        return value, False
    if spec_sign == "expense_positive":
        if value < 0:
            return -value, True
        return value, False
    if spec_sign == "tax_expense":
        normalized = normalize_label(label)
        if normalized.startswith("(benefit from)"):
            # Labels such as "(Benefit from) provision for income taxes" already
            # print benefits in parentheses (negative) and expenses positive.
            adjusted = value
        elif "benefit from" in normalized:
            if "provision" in normalized:
                # "Benefit from (provision for) income taxes": benefits are
                # printed positive and provisions in parentheses; reverse the
                # printed sign so expense is positive and benefit is negative.
                adjusted = -value
            else:
                adjusted = -abs(value)
        elif "benefit" in normalized:
            adjusted = -abs(value)
        else:
            # Regular tax expense labels: US GAAP prints expenses positive,
            # IFRS/HKFRS often prints expenses in parentheses (negative).
            adjusted = abs(value)
        return adjusted, adjusted != value
    return value, False


def _source_record(
    row: RawRow,
    column: int,
    value_before_scaling: float,
    reported_value: float,
    sign_adjusted: bool,
    raw: RawStatement,
) -> dict[str, Any]:
    raw_value = row.raw_values[column] if column < len(row.raw_values) else None
    return {
        "page": row.page,
        "sheet": row.sheet,
        "raw_label": row.label,
        "raw_value": raw_value,
        "reported_value": reported_value,
        "raw_unit": raw.unit_label,
        "unit_scale": raw.unit_scale,
        "value_before_scaling": value_before_scaling,
        "sign_adjusted": sign_adjusted,
        "note_ref": row.note_ref,
    }


def _row_location(row: RawRow) -> str:
    if row.page is not None:
        return f"page {row.page}"
    if row.sheet:
        return f"sheet '{row.sheet}'"
    return "source row"


def _field_entry_from_matches(
    field_name: str,
    matches: list[tuple[RawRow, str]],
    raw: RawStatement,
    period_ids: list[str],
    warnings: list[str],
) -> dict[str, Any]:
    spec = FIELD_SPECS[field_name]
    # Per-share amounts are quoted in currency per share even when the statement
    # is presented in thousands/millions; they are never multiplied by the unit scale.
    value_scale = 1.0 if spec.unit == "per_share" else raw.unit_scale
    values: dict[str, float] = {}
    provenance: dict[str, Any] = {}
    if spec.aggregation == "single":
        row, method = matches[0]
        if len(matches) > 1:
            labels = ", ".join(f"'{m[0].label}'" for m in matches[1:4])
            warnings.append(
                f"Field '{field_name}' matched {len(matches)} rows in {raw.statement_type}; "
                f"kept the first ('{row.label}') and ignored: {labels}."
            )
        for col, period_id in enumerate(period_ids):
            if col >= len(row.values) or row.values[col] is None:
                continue
            adjusted, sign_adjusted = _apply_sign(spec.sign, row.label, row.values[col])
            values[period_id] = normalize_value(adjusted, value_scale)
            provenance[period_id] = {
                "status": "extracted",
                "mapping_method": method,
                "aggregation": "single",
                "sources": [_source_record(row, col, adjusted, row.values[col], sign_adjusted, raw)],
            }
        label = row.label
    else:
        # Repeated identical or ambiguous labels are extraction artifacts, not
        # separate financial components; keep the first occurrence and warn so
        # aggregated fields are never double-counted.
        deduped: list[tuple[RawRow, str]] = []
        seen_labels: dict[str, RawRow] = {}
        for row, method in matches:
            key = normalize_label(row.label)
            if key in seen_labels:
                first = seen_labels[key]
                same_values = list(row.values[: len(period_ids)]) == list(first.values[: len(period_ids)])
                detail = (
                    "identical values treated as a repeated extraction artifact"
                    if same_values else "different values make the repeat ambiguous"
                )
                warnings.append(
                    f"Field '{field_name}' ({raw.statement_type}) matched repeated label '{row.label}' at "
                    f"{_row_location(first)} and {_row_location(row)}; kept the first occurrence and ignored the "
                    f"repeat to avoid double-counting ({detail})."
                )
                continue
            seen_labels[key] = row
            deduped.append((row, method))
        matches = deduped
        if not matches:
            return {
                "label": "", "status": "extracted", "kind": spec.kind,
                "unit": "currency per share" if spec.unit == "per_share" else "currency",
                "description": spec.description, "values": {}, "provenance": {},
            }
        for col, period_id in enumerate(period_ids):
            component_values: list[float] = []
            sources: list[dict[str, Any]] = []
            complete = True
            for row, method in matches:
                if col >= len(row.values) or row.values[col] is None:
                    complete = False
                    break
                adjusted, sign_adjusted = _apply_sign(spec.sign, row.label, row.values[col])
                component_values.append(adjusted)
                source = _source_record(row, col, adjusted, row.values[col], sign_adjusted, raw)
                source["mapping_method"] = method
                sources.append(source)
            if not complete:
                warnings.append(
                    f"Field '{field_name}' ({raw.statement_type}) could not be summed for period {period_id}: "
                    "at least one component row has no value in that period."
                )
                continue
            total = sum(component_values)
            values[period_id] = normalize_value(total, value_scale)
            provenance[period_id] = {
                "status": "extracted",
                "mapping_method": f"sum_of_components ({len(matches)} rows)",
                "aggregation": "sum",
                "sources": sources,
            }
        label = "; ".join(m[0].label for m in matches)

    return {
        "label": label,
        "status": "extracted",
        "kind": spec.kind,
        "unit": "currency per share" if spec.unit == "per_share" else "currency",
        "description": spec.description,
        "values": values,
        "provenance": provenance,
    }


def _add_derived(
    fields: dict[str, dict[str, Any]],
    name: str,
    formula: str,
    input_fields: list[str],
    compute: Callable[[str], float | None],
    period_ids: list[str],
) -> None:
    if name in fields and fields[name].get("values"):
        return
    values: dict[str, float] = {}
    provenance: dict[str, Any] = {}
    for period_id in period_ids:
        value = compute(period_id)
        if value is None:
            continue
        values[period_id] = value
        inputs = {f: fields[f]["values"][period_id] for f in input_fields}
        sources: list[dict[str, Any]] = []
        for f in input_fields:
            for source in fields[f]["provenance"][period_id].get("sources", []):
                item = dict(source)
                item["field"] = f
                sources.append(item)
        provenance[period_id] = {
            "status": "derived",
            "mapping_method": "derived",
            "aggregation": "derived",
            "formula": formula,
            "input_fields": input_fields,
            "inputs": inputs,
            "sources": sources,
        }
    if not values:
        return
    spec = FIELD_SPECS.get(name)
    fields[name] = {
        "label": f"{spec.label} (derived)" if spec else f"{name.replace('_', ' ').title()} (derived)",
        "status": "derived",
        "kind": spec.kind if spec else "stock",
        "unit": "currency",
        "description": spec.description if spec else "",
        "derivation": formula,
        "input_fields": input_fields,
        "values": values,
        "provenance": provenance,
    }


def _derive_income(fields: dict[str, dict[str, Any]], period_ids: list[str]) -> None:
    def gross_profit(period_id: str) -> float | None:
        if "revenue" not in fields or "cost_of_revenue" not in fields:
            return None
        revenue = fields["revenue"]["values"].get(period_id)
        cost = fields["cost_of_revenue"]["values"].get(period_id)
        if revenue is None or cost is None:
            return None
        return revenue - cost

    if "gross_profit" not in fields and "revenue" in fields and "cost_of_revenue" in fields:
        _add_derived(
            fields, "gross_profit", "gross_profit = revenue - cost_of_revenue",
            ["revenue", "cost_of_revenue"], gross_profit, period_ids,
        )

    has_sga = bool(fields.get("selling_general_and_administrative_expenses", {}).get("values"))
    available: list[str] = []
    if has_sga:
        available.append("selling_general_and_administrative_expenses")
    else:
        if fields.get("selling_and_marketing_expenses", {}).get("values"):
            available.append("selling_and_marketing_expenses")
        if fields.get("general_and_administrative_expenses", {}).get("values"):
            available.append("general_and_administrative_expenses")
    if fields.get("research_and_development_expenses", {}).get("values"):
        available.append("research_and_development_expenses")
    if fields.get("other_operating_expenses", {}).get("values"):
        available.append("other_operating_expenses")
    if "operating_expenses" not in fields and len(available) >= 2:
        formula = "operating_expenses = " + " + ".join(available)
        note = "Derived from separately reported operating expense lines; any reported line not mapped to a component field is not included."

        def opex(period_id: str) -> float | None:
            total = 0.0
            for name in available:
                value = fields[name]["values"].get(period_id)
                if value is None:
                    return None
                total += value
            return total

        _add_derived(fields, "operating_expenses", formula, available, opex, period_ids)
        if "operating_expenses" in fields:
            fields["operating_expenses"]["derivation_note"] = note


def _derive_balance(fields: dict[str, dict[str, Any]], period_ids: list[str], warnings: list[str]) -> None:
    debt_components = [name for name in ("short_term_debt", "long_term_debt") if name in fields and fields[name].get("values")]
    if "total_debt" not in fields and debt_components:
        formula = "total_debt = " + " + ".join(debt_components)
        missing_components = [name for name in ("short_term_debt", "long_term_debt") if name not in debt_components]

        def total_debt(period_id: str) -> float | None:
            total = 0.0
            for name in debt_components:
                value = fields[name]["values"].get(period_id)
                if value is None:
                    return None
                total += value
            return total

        _add_derived(fields, "total_debt", formula, debt_components, total_debt, period_ids)
        if "total_debt" in fields:
            fields["total_debt"]["label"] = "Total Debt (derived)"
            fields["total_debt"]["kind"] = "stock"
            fields["total_debt"]["unit"] = "currency"
            if missing_components:
                missing_text = ", ".join(missing_components)
                fields["total_debt"]["description"] = (
                    "Total interest-bearing debt derived from reported components only. "
                    f"{missing_text} was not reported and is excluded (not measured as zero)."
                )
                fields["total_debt"]["incomplete"] = True
                fields["total_debt"]["missing_components"] = list(missing_components)
                warnings.append(
                    f"total_debt ({fields['total_debt']['label']}) was derived from reported components "
                    f"({', '.join(debt_components)}) only; {missing_text} was not reported and is excluded, "
                    "not measured as zero. Verify the debt total before relying on leverage ratios."
                )
            else:
                fields["total_debt"]["description"] = (
                    "Total interest-bearing debt = sum of reported short-term and long-term debt components."
                )
        if "total_debt" in fields:
            missing_periods = [pid for pid in period_ids if pid not in fields["total_debt"]["values"]]
            if missing_periods:
                warnings.append(
                    f"total_debt could not be derived for period(s) {', '.join(missing_periods)}: "
                    "at least one reported debt component has no value in that period."
                )

    if "total_equity" not in fields and "total_assets" in fields and "total_liabilities" in fields:
        def equity(period_id: str) -> float | None:
            assets = fields["total_assets"]["values"].get(period_id)
            liabilities = fields["total_liabilities"]["values"].get(period_id)
            if assets is None or liabilities is None:
                return None
            return assets - liabilities

        _add_derived(
            fields, "total_equity", "total_equity = total_assets - total_liabilities",
            ["total_assets", "total_liabilities"], equity, period_ids,
        )

    if "total_liabilities" not in fields and "total_assets" in fields and "total_equity" in fields:
        def liabilities(period_id: str) -> float | None:
            assets = fields["total_assets"]["values"].get(period_id)
            equity_value = fields["total_equity"]["values"].get(period_id)
            if assets is None or equity_value is None:
                return None
            return assets - equity_value

        _add_derived(
            fields, "total_liabilities", "total_liabilities = total_assets - total_equity",
            ["total_assets", "total_equity"], liabilities, period_ids,
        )

    # total_debt is a derived-only field (no raw registry spec); ensure metadata.
    if "total_debt" in fields:
        fields["total_debt"].setdefault("kind", "stock")
        fields["total_debt"].setdefault("unit", "currency")


def normalize_statement(raw: RawStatement, adapter: StandardAdapter) -> dict[str, Any]:
    """Map and normalize one raw statement into the canonical statement structure."""
    period_ids = [period["id"] for period in raw.periods]
    fields: dict[str, dict[str, Any]] = {}
    warnings: list[str] = list(raw.warnings)
    grouped: dict[str, list[tuple[RawRow, str]]] = {}
    unmapped: dict[str, int] = {}
    context_warnings: set[str] = set()

    for row in raw.rows:
        result = match_field(raw.statement_type, row.label, row.section, adapter.key)
        if result.context_warning:
            if result.context_warning not in context_warnings:
                context_warnings.add(result.context_warning)
                warnings.append(result.context_warning)
        if result.field is None:
            key = row.label
            unmapped[key] = unmapped.get(key, 0) + 1
            continue
        grouped.setdefault(result.field, []).append((row, result.method or "unknown"))
        # A combined "basic and diluted" EPS line reports both EPS measures.
        if (
            raw.statement_type == "income_statement"
            and result.field == "basic_eps"
            and "basic and diluted" in normalize_label(row.label)
        ):
            grouped.setdefault("diluted_eps", []).append((row, "combined_basic_and_diluted_eps"))

    ordered_names = [spec.name for spec in SPECS_BY_STATEMENT[raw.statement_type] if spec.name in grouped]
    for field_name in ordered_names:
        entry = _field_entry_from_matches(field_name, grouped[field_name], raw, period_ids, warnings)
        if entry["values"]:
            fields[field_name] = entry
        else:
            warnings.append(f"Field '{field_name}' was matched in {raw.statement_type} but produced no usable values.")

    if raw.statement_type == "income_statement":
        _derive_income(fields, period_ids)
    elif raw.statement_type == "balance_sheet":
        _derive_balance(fields, period_ids, warnings)

    if "total_debt" in fields:
        fields = _insert_total_debt_ordered(fields)

    unmapped_labels = [{"label": label, "row_count": count} for label, count in list(unmapped.items())[:_MAX_UNMAPPED_LABELS]]

    return {
        "located": True,
        "statement_type": raw.statement_type,
        "scope": raw.scope,
        "title": raw.title,
        "currency": raw.currency_code,
        "reporting_unit": raw.unit_label,
        "unit_scale": raw.unit_scale,
        "unit_evidence": raw.unit_evidence,
        "currency_evidence": raw.currency_evidence,
        "periods": period_ids,
        "period_metadata": {period["id"]: {k: v for k, v in period.items() if k != "id"} for period in raw.periods},
        "source_pages": list(raw.pages),
        "source_sheets": list(raw.sheet_names),
        "fields": fields,
        "unmapped_row_count": sum(unmapped.values()),
        "unmapped_labels": unmapped_labels,
        "warnings": warnings,
    }


def _insert_total_debt_ordered(fields: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    if "total_debt" not in fields:
        return fields
    order = [
        "cash_and_cash_equivalents", "restricted_cash", "short_term_investments", "accounts_receivable",
        "inventory", "current_assets", "non_current_assets", "total_assets", "accounts_payable",
        "short_term_debt", "long_term_debt", "total_debt", "current_liabilities", "non_current_liabilities",
        "total_liabilities", "equity_attributable_to_owners", "non_controlling_interests", "total_equity",
        "total_liabilities_and_equity",
    ]
    ordered: dict[str, dict[str, Any]] = {}
    for name in order:
        if name in fields:
            ordered[name] = fields[name]
    for name, value in fields.items():
        if name not in ordered:
            ordered[name] = value
    return ordered
