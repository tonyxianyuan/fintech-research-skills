"""Validation and data-quality helpers for Stock Comparison inputs.

Validation never repairs or fabricates data. It returns structured issue
records and, for market snapshots, a cleaned copy whose unknown fields are
explicitly ``None`` or ``"unknown"``.
"""
from __future__ import annotations

from typing import Any

from .models import InputValidationError, issue
from .normalization.currency import normalize_currency
from .normalization.periods import parse_date
from .normalization.ticker import normalize_ticker


def summarize_issues(issues: list[dict[str, Any]]) -> dict[str, int]:
    summary = {"error": 0, "warning": 0, "info": 0, "total": len(issues)}
    for item in issues:
        severity = item.get("severity", "warning")
        if severity in summary:
            summary[severity] += 1
    return summary


def _has_issue(issues: list[dict[str, Any]], field: str, severity: str = "error") -> bool:
    return any(item.get("field") == field and item.get("severity") == severity for item in issues)


def validate_snapshot(raw: dict[str, Any], ticker_spec: dict[str, Any]) -> dict[str, Any]:
    """Validate one canonical market snapshot for a requested company."""
    ticker = ticker_spec["ticker"]
    issues: list[dict[str, Any]] = [dict(item) for item in raw.get("issues", [])]
    for item in issues:
        item.setdefault("scope", "market_snapshot")
        item.setdefault("ticker", ticker)

    # Ticker consistency
    ticker_raw = raw.get("ticker_raw") or raw.get("ticker")
    if not ticker_raw:
        issues.append(issue(
            "missing_ticker",
            "Market snapshot has no ticker; it cannot be matched to a requested company.",
            severity="error", scope="market_snapshot", ticker=ticker, field="ticker",
        ))
    else:
        try:
            normalized = normalize_ticker(ticker_raw, raw.get("market"))["normalized"]
        except InputValidationError as exc:
            issues.append(issue(
                "invalid_ticker", f"Market snapshot ticker '{ticker_raw}' is invalid: {exc.message}",
                severity="error", scope="market_snapshot", ticker=ticker, field="ticker",
            ))
        else:
            if normalized != ticker:
                issues.append(issue(
                    "ticker_mismatch",
                    f"Market snapshot is labelled '{ticker_raw}' ({normalized}) but was supplied for '{ticker}'.",
                    severity="error", scope="market_snapshot", ticker=ticker, field="ticker",
                ))

    # Observation date
    observation_date: str | None = None
    try:
        observation_date = parse_date(raw.get("observation_date"), field="observation_date").isoformat()
    except InputValidationError as exc:
        if not _has_issue(issues, "observation_date"):
            issues.append(issue(
                "invalid_observation_date",
                f"Market snapshot observation_date is invalid: {exc.message}",
                severity="error", scope="market_snapshot", ticker=ticker, field="observation_date",
            ))

    # Price
    price = raw.get("price")
    if price is None:
        if not _has_issue(issues, "price"):
            issues.append(issue(
                "missing_price",
                "Market snapshot is missing the share price required for valuation.",
                severity="error", scope="market_snapshot", ticker=ticker, field="price",
            ))
    elif price <= 0:
        if not any(item.get("field") == "price" and item.get("code") == "non_positive_price" for item in issues):
            issues.append(issue(
                "non_positive_price",
                f"Market snapshot share price must be strictly positive, got {price}.",
                severity="error", scope="market_snapshot", ticker=ticker, field="price",
            ))

    # Trading currency
    currency: str | None = None
    raw_currency = raw.get("currency")
    if raw_currency:
        try:
            currency = normalize_currency(raw_currency)
        except InputValidationError as exc:
            issues.append(issue(
                "unsupported_currency",
                f"Market snapshot trading currency is unsupported: {exc.message}",
                severity="error", scope="market_snapshot", ticker=ticker, field="currency",
            ))
    elif not _has_issue(issues, "currency"):
        issues.append(issue(
            "missing_currency",
            "Market snapshot is missing the trading currency required for valuation.",
            severity="error", scope="market_snapshot", ticker=ticker, field="currency",
        ))

    # Shares outstanding (required for share-count metrics; malformed values are skipped, not repaired)
    shares = raw.get("shares_outstanding")
    if shares is not None and shares <= 0:
        issues.append(issue(
            "invalid_shares_outstanding",
            f"Shares outstanding must be strictly positive, got {shares}; share-count metrics are skipped.",
            severity="warning", scope="market_snapshot", ticker=ticker, field="shares_outstanding",
        ))
        shares = None
    elif shares is None and not _has_issue(issues, "shares_outstanding", "warning"):
        issues.append(issue(
            "missing_shares_outstanding",
            "Shares outstanding is unavailable; market capitalization, P/B, P/S and EV are skipped.",
            severity="warning", scope="market_snapshot", ticker=ticker, field="shares_outstanding",
        ))

    market_cap_provided = raw.get("market_cap_provided")
    if market_cap_provided is not None and market_cap_provided <= 0:
        issues.append(issue(
            "invalid_market_cap",
            "Provided market_cap must be strictly positive; the value is ignored.",
            severity="warning", scope="market_snapshot", ticker=ticker, field="market_cap",
        ))
        market_cap_provided = None

    # Recommended descriptive fields
    market = raw.get("market")
    resolved_market = ticker_spec["market"]
    if market:
        normalized_market = str(market).strip().upper()
        if normalized_market not in ("US", "HK"):
            issues.append(issue(
                "invalid_market", f"Market snapshot market '{market}' is not US or HK; inferred market '{resolved_market}' is used.",
                severity="warning", scope="market_snapshot", ticker=ticker, field="market",
            ))
        elif normalized_market != resolved_market:
            issues.append(issue(
                "market_mismatch",
                f"Market snapshot market '{normalized_market}' differs from ticker-implied market '{resolved_market}'.",
                severity="warning", scope="market_snapshot", ticker=ticker, field="market",
            ))
    for field, label in (
        ("company_name", "company name"),
        ("share_class", "share class"),
        ("data_timestamp", "data timestamp"),
    ):
        if not raw.get(field):
            issues.append(issue(
                "missing_snapshot_field",
                f"Market snapshot is missing recommended field '{field}' ({label}).",
                severity="warning", scope="market_snapshot", ticker=ticker, field=field,
            ))

    source = raw.get("source")
    if not source:
        source = "unknown"
        issues.append(issue(
            "missing_source",
            "Market snapshot source is unavailable and is recorded as 'unknown'.",
            severity="warning", scope="market_snapshot", ticker=ticker, field="source",
        ))

    # Optional snapshot-level FX rate
    snapshot_fx: dict[str, Any] | None = None
    fx_fields_present = any(
        raw.get(key) is not None
        for key in ("exchange_rate", "exchange_rate_to", "exchange_rate_date", "exchange_rate_source")
    )
    if fx_fields_present:
        rate = raw.get("exchange_rate")
        target_raw = raw.get("exchange_rate_to")
        rate_date_raw = raw.get("exchange_rate_date")
        rate_source = raw.get("exchange_rate_source") or (source if source != "unknown" else None)
        problem: str | None = None
        target_currency = None
        rate_date = None
        if rate is None or rate <= 0:
            problem = "exchange_rate must be a strictly positive number."
        if target_raw:
            try:
                target_currency = normalize_currency(target_raw)
            except InputValidationError as exc:
                problem = exc.message
        else:
            problem = "exchange_rate_to is required for a snapshot-level exchange rate."
        if rate_date_raw:
            try:
                rate_date = parse_date(rate_date_raw, field="exchange_rate_date").isoformat()
            except InputValidationError as exc:
                problem = exc.message
        else:
            problem = "exchange_rate_date is required for a snapshot-level exchange rate."
        if not rate_source:
            problem = "exchange_rate_source (or snapshot source) is required for a snapshot-level exchange rate."
        if problem is None and currency is not None and target_currency == currency:
            problem = "Snapshot-level exchange rate targets the same currency as the trading currency."
        if problem:
            issues.append(issue(
                "incomplete_snapshot_fx_rate",
                f"Snapshot-level exchange rate was ignored: {problem}",
                severity="warning", scope="market_snapshot", ticker=ticker, field="exchange_rate",
            ))
        else:
            snapshot_fx = {
                "source_currency": currency,
                "target_currency": target_currency,
                "rate": rate,
                "rate_date": rate_date,
                "source": rate_source,
            }

    forward_eps = raw.get("forward_eps")
    licensing = {
        key: value for key, value in (raw.get("licensing") or {}).items()
        if value not in (None, "")
    }
    clean = {
        "ticker": ticker,
        "original_ticker": ticker_spec.get("original_ticker"),
        "company_name": raw.get("company_name"),
        "market": resolved_market,
        "observation_date": observation_date,
        "price": price,
        "currency": currency,
        "shares_outstanding": shares,
        "share_class": raw.get("share_class"),
        "market_cap_provided": market_cap_provided,
        "source": source,
        "data_timestamp": raw.get("data_timestamp"),
        "forward_eps": forward_eps,
        "forward_eps_period": raw.get("forward_eps_period"),
        "forward_eps_source": raw.get("forward_eps_source"),
        "snapshot_fx": snapshot_fx,
        "licensing": licensing,
    }
    errors = [item for item in issues if item.get("severity") == "error"]
    return {
        "snapshot": clean,
        "issues": issues,
        "valid": not errors and observation_date is not None and price is not None and price > 0 and currency is not None,
        "errors": len(errors),
    }
