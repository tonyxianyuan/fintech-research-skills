"""Ticker normalization for US and Hong Kong listed securities.

Conventions:
- US tickers are upper-case symbols such as ``AAPL`` or class-share symbols
  such as ``BRK.B`` / ``BRK-B``.
- Hong Kong tickers use the 4-digit zero-padded code with a ``.HK`` suffix,
  for example ``0700.HK``, ``1810.HK`` and ``9988.HK``. Common inputs such as
  ``700.HK``, ``00700.HK`` or a bare code with ``market="HK"`` normalize to the
  same canonical form.
- A bare numeric code without an explicit exchange is ambiguous and is
  rejected; the original ticker is always preserved in the result.
"""
from __future__ import annotations

import re
from typing import Any, Iterable

from ..models import InputValidationError

_HK_CODE_RE = re.compile(r"^\d{1,5}$")
_US_TICKER_RE = re.compile(r"^[A-Z][A-Z0-9]{0,6}(?:[.\-][A-Z0-9]{1,4})?$")

_MARKET_ALIASES = {
    "US": "US",
    "USA": "US",
    "NASDAQ": "US",
    "NYSE": "US",
    "AMEX": "US",
    "HK": "HK",
    "HKEX": "HK",
    "HKG": "HK",
    "HONGKONG": "HK",
}


def _normalize_market(market: Any) -> str | None:
    if market is None:
        return None
    text = str(market).strip().upper().replace(" ", "").replace("-", "")
    if not text:
        return None
    if text in _MARKET_ALIASES:
        return _MARKET_ALIASES[text]
    raise InputValidationError(
        f"Unsupported market '{market}'. Supported markets: US, HK.",
        code="unsupported_market",
        details={"market": market, "supported": ["US", "HK"]},
    )


def normalize_ticker(raw: Any, market: Any = None) -> dict[str, Any]:
    """Normalize one ticker and return original, normalized, market and notes."""
    if not isinstance(raw, str) or not raw.strip():
        raise InputValidationError(
            "Ticker must be a non-empty string.",
            code="invalid_ticker",
            details={"ticker": raw},
        )
    original = raw.strip()
    market_hint = _normalize_market(market)
    text = original.upper().replace(" ", "")
    notes: list[str] = []

    suffix_market: str | None = None
    if text.endswith(".HK"):
        suffix_market = "HK"
        text = text[:-3]
    elif text.endswith(".US"):
        suffix_market = "US"
        text = text[:-3]
    if suffix_market and market_hint and suffix_market != market_hint:
        raise InputValidationError(
            f"Ticker '{original}' has a {suffix_market} suffix but market '{market_hint}' was requested.",
            code="ticker_market_conflict",
            details={"ticker": original, "market": market_hint},
        )
    resolved_market = suffix_market or market_hint

    if resolved_market == "HK":
        if not _HK_CODE_RE.match(text):
            raise InputValidationError(
                f"'{original}' is not a valid Hong Kong stock code (expected 1-5 digits, optionally followed by .HK).",
                code="invalid_ticker",
                details={"ticker": original},
            )
        code = str(int(text)).zfill(4)
        normalized = f"{code}.HK"
        if text != code:
            notes.append(f"Hong Kong code normalized from '{text}' to '{code}'.")
        return {
            "original": original,
            "normalized": normalized,
            "market": "HK",
            "notes": notes,
        }

    if text.isdigit():
        raise InputValidationError(
            f"Ticker '{original}' is ambiguous: numeric codes require an explicit exchange "
            f"(for example '{original}.HK') or market='HK'.",
            code="ambiguous_ticker",
            details={"ticker": original},
        )
    if not _US_TICKER_RE.match(text):
        raise InputValidationError(
            f"Ticker '{original}' is not a valid US ticker symbol.",
            code="invalid_ticker",
            details={"ticker": original},
        )
    if resolved_market is None:
        resolved_market = "US"
        notes.append("US market inferred from alphabetic ticker format.")
    elif resolved_market != "US":
        raise InputValidationError(
            f"Ticker '{original}' is not a valid ticker for market '{resolved_market}'.",
            code="invalid_ticker",
            details={"ticker": original, "market": resolved_market},
        )
    normalized = text
    return {
        "original": original,
        "normalized": normalized,
        "market": resolved_market,
        "notes": notes,
    }


def normalize_ticker_str(raw: Any, market: Any = None) -> str:
    """Return only the canonical ticker string."""
    return normalize_ticker(raw, market)["normalized"]


def market_for_ticker(normalized_ticker: str) -> str:
    """Return the market implied by a canonical ticker."""
    return "HK" if normalized_ticker.endswith(".HK") else "US"


def normalize_companies(companies: Iterable[Any]) -> list[dict[str, Any]]:
    """Normalize and validate a list of two or more companies."""
    if isinstance(companies, (str, bytes)) or companies is None:
        raise InputValidationError(
            "companies must be a list of tickers (or ticker objects) with at least two entries.",
            code="invalid_companies",
        )
    items = list(companies)
    if len(items) < 2:
        raise InputValidationError(
            "At least two companies are required for a comparison.",
            code="insufficient_companies",
            details={"company_count": len(items)},
        )
    result: list[dict[str, Any]] = []
    seen: dict[str, int] = {}
    for index, item in enumerate(items):
        if isinstance(item, str):
            info = normalize_ticker(item)
            name = None
        elif isinstance(item, dict):
            if "ticker" not in item:
                raise InputValidationError(
                    f"Company entry at index {index} is missing 'ticker'.",
                    code="invalid_companies",
                )
            info = normalize_ticker(item.get("ticker"), item.get("market"))
            name = item.get("name")
            if name is not None and not isinstance(name, str):
                raise InputValidationError(
                    f"Company name at index {index} must be a string.",
                    code="invalid_companies",
                )
        else:
            raise InputValidationError(
                f"Company entry at index {index} must be a ticker string or an object with 'ticker'.",
                code="invalid_companies",
            )
        ticker = info["normalized"]
        if ticker in seen:
            raise InputValidationError(
                f"Duplicate company in comparison: '{ticker}' (entries {seen[ticker]} and {index}).",
                code="duplicate_company",
                details={"ticker": ticker},
            )
        seen[ticker] = index
        result.append({
            "ticker": ticker,
            "original_ticker": info["original"],
            "market": info["market"],
            "name": name or None,
            "notes": info["notes"],
        })
    return result
