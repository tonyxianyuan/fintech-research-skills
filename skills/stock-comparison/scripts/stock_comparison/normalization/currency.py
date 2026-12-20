"""Currency codes, manual FX records and explicit currency conversion.

Conventions:
- Supported currencies: USD, HKD and CNY (alias RMB).
- An FX record states ``1 source_currency = rate target_currency`` at
  ``rate_date``, with the user-supplied ``source`` of the rate. No exchange rate
  is retrieved, inferred or inverted automatically.
- When several records exist for the same directed pair, the latest
  ``rate_date`` is used unless an ``as_of`` date is supplied, in which case
  the latest record on or before ``as_of`` is used. Conflicting records for
  the same pair and date are rejected.
"""
from __future__ import annotations

import datetime as _dt
import math
from typing import Any

from ..models import InputValidationError
from .periods import parse_date

SUPPORTED_CURRENCIES = ("USD", "HKD", "CNY")

CURRENCY_ALIASES = {
    "RMB": "CNY",
    "CNY": "CNY",
    "US$": "USD",
    "HK$": "HKD",
    "人民币": "CNY",
    "人民币元": "CNY",
    "港元": "HKD",
    "港币": "HKD",
    "美元": "USD",
}


def normalize_currency(raw: Any) -> str:
    """Return a canonical supported currency code or raise a validation error."""
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        raise InputValidationError(
            "Currency code is required.",
            code="missing_currency",
            details={"currency": raw},
        )
    text = str(raw).strip().upper()
    text = CURRENCY_ALIASES.get(text, text)
    if text not in SUPPORTED_CURRENCIES:
        raise InputValidationError(
            f"Unsupported currency '{raw}'. Supported currencies: {', '.join(SUPPORTED_CURRENCIES)}.",
            code="unsupported_currency",
            details={"currency": raw, "supported": list(SUPPORTED_CURRENCIES)},
        )
    return text


def normalize_fx_rates(records: Any) -> list[dict[str, Any]]:
    """Validate and normalize user-supplied FX rate records."""
    if records is None:
        return []
    if not isinstance(records, (list, tuple)):
        raise InputValidationError(
            "fx_rates must be a list of FX rate records.",
            code="invalid_fx_rates",
            details={"type": type(records).__name__},
        )
    normalized: list[dict[str, Any]] = []
    seen: dict[tuple[str, str, str], float] = {}
    for index, raw in enumerate(records):
        if not isinstance(raw, dict):
            raise InputValidationError(
                f"FX rate record at index {index} must be an object.",
                code="invalid_fx_rates",
            )
        try:
            source_currency = normalize_currency(raw.get("source_currency") or raw.get("from_currency") or raw.get("from"))
            target_currency = normalize_currency(raw.get("target_currency") or raw.get("to_currency") or raw.get("to"))
        except InputValidationError as exc:
            raise InputValidationError(
                f"FX rate record at index {index}: {exc.message}",
                code=exc.code,
                details={"index": index, **exc.details},
            ) from exc
        if source_currency == target_currency:
            raise InputValidationError(
                f"FX rate record at index {index} has identical source and target currency '{source_currency}'.",
                code="invalid_fx_rate",
                details={"index": index},
            )
        rate_raw = raw.get("rate")
        rate = _coerce_rate(rate_raw)
        if rate is None or rate <= 0:
            raise InputValidationError(
                f"FX rate record at index {index} requires a finite, strictly positive 'rate'.",
                code="invalid_fx_rate",
                details={"index": index, "rate": rate_raw},
            )
        rate_date_raw = raw.get("rate_date") or raw.get("date")
        try:
            rate_date = parse_date(rate_date_raw, field="rate_date").isoformat()
        except InputValidationError as exc:
            raise InputValidationError(
                f"FX rate record at index {index}: {exc.message}",
                code="invalid_fx_rate",
                details={"index": index, "rate_date": rate_date_raw},
            ) from exc
        rate_source = raw.get("source") or raw.get("rate_source")
        if not isinstance(rate_source, str) or not rate_source.strip():
            raise InputValidationError(
                f"FX rate record at index {index} requires a non-empty 'source' describing where the rate came from.",
                code="invalid_fx_rate",
                details={"index": index},
            )
        key = (source_currency, target_currency, rate_date)
        if key in seen:
            if abs(seen[key] - rate) > 1e-12 * max(1.0, abs(rate)):
                raise InputValidationError(
                    f"Conflicting FX rates for {source_currency}->{target_currency} on {rate_date}.",
                    code="conflicting_fx_rates",
                    details={"index": index, "pair": f"{source_currency}->{target_currency}", "rate_date": rate_date},
                )
            continue
        seen[key] = rate
        normalized.append({
            "source_currency": source_currency,
            "target_currency": target_currency,
            "rate": rate,
            "rate_date": rate_date,
            "source": rate_source.strip(),
            "direction": "source_to_target",
            "direction_label": f"1 {source_currency} = {rate:g} {target_currency}",
        })
    return normalized


def _coerce_rate(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    elif isinstance(value, str):
        text = value.strip().replace(",", "")
        if not text:
            return None
        try:
            number = float(text)
        except ValueError:
            return None
    else:
        return None
    return number if math.isfinite(number) else None


def find_fx_rate(
    fx_rates: list[dict[str, Any]] | None,
    source_currency: str,
    target_currency: str,
    *,
    as_of: str | _dt.date | None = None,
) -> dict[str, Any] | None:
    """Return the selected FX record for a directed pair, or None."""
    if source_currency == target_currency:
        return None
    as_of_date = parse_date(as_of, "as_of").isoformat() if as_of is not None else None
    candidates = [
        record for record in (fx_rates or [])
        if record.get("source_currency") == source_currency
        and record.get("target_currency") == target_currency
        and (as_of_date is None or str(record.get("rate_date")) <= as_of_date)
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda record: str(record.get("rate_date")))


def convert_amount(
    amount: float,
    source_currency: str,
    target_currency: str,
    fx_rates: list[dict[str, Any]] | None,
    *,
    as_of: str | _dt.date | None = None,
    label: str = "amount",
) -> dict[str, Any]:
    """Convert an amount with an explicit FX record; never invents a rate."""
    if amount is None or not math.isfinite(float(amount)):
        return {"status": "skipped", "value": None, "conversion": None, "reason": f"{label} is not a finite number."}
    source = normalize_currency(source_currency)
    target = normalize_currency(target_currency)
    if source == target:
        return {"status": "computed", "value": float(amount), "conversion": None, "reason": None}
    record = find_fx_rate(fx_rates, source, target, as_of=as_of)
    if record is None:
        return {
            "status": "skipped",
            "value": None,
            "conversion": None,
            "reason": (
                f"Missing FX rate to convert {label} from {source} to {target}; supply a user-provided "
                f"fx_rates record with source_currency='{source}', target_currency='{target}', rate, rate_date and source."
            ),
        }
    value = float(amount) * record["rate"]
    if not math.isfinite(value):
        return {"status": "skipped", "value": None, "conversion": None, "reason": f"FX conversion of {label} produced a non-finite value."}
    return {
        "status": "computed",
        "value": value,
        "reason": None,
        "conversion": {
            "source_currency": source,
            "target_currency": target,
            "rate": record["rate"],
            "rate_date": record["rate_date"],
            "rate_source": record["source"],
            "direction": "source_to_target",
            "direction_label": f"1 {source} = {record['rate']:g} {target}",
            "formula": f"{label}_target = {label}_source x {record['rate']:g}",
        },
    }
