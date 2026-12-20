"""Currency and reporting-unit detection and normalization rules.

No foreign-exchange conversion is ever performed. Values are converted only
from the reported unit (thousands, millions, ...) into currency units by
multiplying with the unit scale. The original label and unit are preserved in
the provenance records.
"""
from __future__ import annotations

import re
from typing import Any

CURRENCY_CODES = ("USD", "HKD", "CNY")

CURRENCY_LABELS = {
    "USD": "US Dollar",
    "HKD": "Hong Kong Dollar",
    "CNY": "Chinese Yuan (RMB)",
}

# Explicit currency tokens found in statement headers or notes.
CURRENCY_PATTERNS: tuple[tuple[str, str, str], ...] = (
    # (code, symbol as printed, regex)
    ("USD", "US$", r"\bUS\$|\bUSD\b"),
    ("USD", "$", r"\bUS\s*dollars?\b"),
    ("HKD", "HK$", r"\bHK\$|\bHKD\b|港幣|港币|港元"),
    ("CNY", "RMB", r"\bRMB\b|\bRenminbi\b|人民币|人民幣|\bCNY\b"),
)

# Unit patterns, ordered so that longer/qualified forms win.
# Each entry: (regex on lower-cased header text, canonical label, scale)
UNIT_PATTERNS: tuple[tuple[str, str, float], ...] = (
    (r"in\s+billions?\b|\bbillions?\b", "billions", 1_000_000_000.0),
    (r"in\s+millions?\b|\bmillions?\b|['’]million\b", "millions", 1_000_000.0),
    (r"in\s+thousands?\b|\bthousands?\b|['’]000\b", "thousands", 1_000.0),
    (r"百萬元|百万元", "millions", 1_000_000.0),
    (r"億元|亿元", "hundred millions", 100_000_000.0),
    (r"千元", "thousands", 1_000.0),
    (r"in\s+units?\b", "units", 1.0),
)

_TRAILING_NUMBER_RE = re.compile(r"^\s*[\(\[]?\s*\$?\s*([-+]?[\d,]+(?:\.\d+)?)\s*[\)\]]?\s*$")


def detect_currency(
    header_text: str,
    statement_text: str = "",
    *,
    market: str | None = None,
) -> dict[str, Any]:
    """Detect the reporting currency from statement header text.

    Returns ``{"code", "symbol", "evidence"}``. ``code`` is ``None`` when no
    currency can be established from disclosures. A plain ``$`` is accepted as
    USD only when the document is identified as a US filing (``market == "US"``);
    the dollar sign alone is never used for other markets.
    """
    for code, symbol, pattern in CURRENCY_PATTERNS:
        match = re.search(pattern, header_text, flags=re.IGNORECASE)
        if match:
            return {
                "code": code,
                "symbol": symbol,
                "evidence": f"header token '{match.group(0).strip()}'",
            }
    if market == "US" and "$" in statement_text:
        return {
            "code": "USD",
            "symbol": "$",
            "evidence": "dollar amounts present in a US filing (Form 10-K / SEC filing)",
        }
    return {"code": None, "symbol": None, "evidence": None}


def detect_unit(header_text: str) -> dict[str, Any]:
    """Detect the reporting unit from statement header text.

    Returns ``{"label", "scale", "evidence", "detected"}``. When nothing is
    detected the unit is left as ``units`` with ``detected=False`` so callers
    can warn instead of silently assuming a scale.
    """
    lowered = header_text.lower()
    for pattern, label, scale in UNIT_PATTERNS:
        match = re.search(pattern, lowered)
        if match:
            return {
                "label": label,
                "scale": scale,
                "evidence": match.group(0).strip(),
                "detected": True,
            }
    return {"label": "units", "scale": 1.0, "evidence": None, "detected": False}


def parse_unit_hint(hint: str | None) -> dict[str, Any] | None:
    """Parse an explicit unit hint such as ``"thousands"`` or ``"RMB'000"``."""
    if not hint:
        return None
    result = detect_unit(str(hint))
    if result["detected"]:
        return result
    # Accept a bare canonical label such as "units".
    text = str(hint).strip().lower()
    if text in ("unit", "units", "unit(s)"):
        return {"label": "units", "scale": 1.0, "evidence": str(hint), "detected": True}
    return None


def normalize_value(value: float | None, unit_scale: float) -> float | None:
    """Convert a reported value into currency units using the unit scale."""
    if value is None:
        return None
    return value * unit_scale


def parse_numeric_cell(cell: Any) -> float | None:
    """Parse a numeric cell that may be a number or a formatted string.

    Handles thousands separators, parentheses for negatives and printed dashes
    (treated as reported nil, i.e. zero). Blank values return ``None`` and are
    never converted to zero.
    """
    if cell is None:
        return None
    if isinstance(cell, bool):
        return None
    if isinstance(cell, (int, float)):
        value = float(cell)
        if value != value:  # NaN
            return None
        return value
    text = str(cell).strip()
    if not text:
        return None
    if text in ("—", "–", "-"):
        return 0.0
    negative = False
    cleaned = text.replace("\u00a0", " ")
    cleaned = re.sub(r"(?i)^(?:US\$|HK\$|RMB|USD|HKD|CNY|¥|\$)\s*", "", cleaned)
    if cleaned.startswith("(") and cleaned.endswith(")"):
        negative = True
        cleaned = cleaned[1:-1]
    cleaned = cleaned.replace("$", "").replace(",", "").strip()
    try:
        value = float(cleaned)
    except ValueError:
        return None
    return -value if negative else value
