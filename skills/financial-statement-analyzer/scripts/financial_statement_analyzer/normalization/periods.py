"""Reporting period detection and period metadata helpers.

Balance sheet values are point-in-time (stock) variables expressed at the
period end date. Income statement and cash flow values cover a duration (flow
variables). Period identifiers are shared across statements only when the
fiscal year and period type agree.
"""
from __future__ import annotations

import calendar
import re
from typing import Any

YEAR_RE = re.compile(r"\b((?:19|20)\d{2})\b")

_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8,
    "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}

_MONTH_DAY_RE = re.compile(
    r"\b(" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + r")\.?\s+(\d{1,2})\b",
    re.IGNORECASE,
)
_DAY_MONTH_RE = re.compile(
    r"\b(\d{1,2})\s+(" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + r")\.?\b",
    re.IGNORECASE,
)


def unique_years(text: str) -> list[int]:
    seen: list[int] = []
    for match in YEAR_RE.finditer(text):
        year = int(match.group(1))
        if year not in seen:
            seen.append(year)
    return seen


def is_year_token(token: Any) -> int | None:
    """Return the year if a cell token is a fiscal year value, else None."""
    if isinstance(token, bool):
        return None
    if isinstance(token, int) and 1990 <= token <= 2100:
        return token
    if isinstance(token, float) and token.is_integer() and 1990 <= token <= 2100:
        return int(token)
    if isinstance(token, str):
        text = token.strip()
        match = re.fullmatch(r"(?:FY)?((?:19|20)\d{2})(?:年度|年|年12月31日)?", text, flags=re.IGNORECASE)
        if match:
            year = int(match.group(1))
            if 1990 <= year <= 2100:
                return year
    return None


def detect_years_from_lines(lines: list[str]) -> list[int]:
    """Detect the ordered reporting-period year columns from header lines.

    The first header line carrying two or more distinct years defines the
    column order (statements are normally presented latest period first).
    Otherwise all distinct years in order of appearance are used.
    """
    for line in lines:
        years = unique_years(line)
        if len(years) >= 2:
            return years[:6]
    collected: list[int] = []
    for line in lines:
        for year in unique_years(line):
            if year not in collected:
                collected.append(year)
    return collected[:6]


def detect_period_type(header_text: str) -> str:
    """Return the duration type of flow statements in the header text."""
    text = header_text.lower()
    if "three months" in text or "three-month" in text or "quarter ended" in text or "quarterly" in text:
        return "quarter"
    if "nine months" in text or "nine-month" in text:
        return "nine_months"
    if "six months" in text or "six-month" in text or "half-year" in text or "half year" in text:
        return "half_year"
    return "annual"


def detect_month_day(header_lines: list[str]) -> tuple[int, int] | None:
    """Detect a month and day from header lines (used for period end dates)."""
    for line in header_lines:
        match = _MONTH_DAY_RE.search(line)
        month = day = None
        if match:
            month = _MONTHS.get(match.group(1).lower().rstrip("."))
            day = int(match.group(2))
        else:
            match = _DAY_MONTH_RE.search(line)
            if match:
                day = int(match.group(1))
                month = _MONTHS.get(match.group(2).lower().rstrip("."))
        if month and day:
            if 1 <= month <= 12 and 1 <= day <= calendar.monthrange(2024, month)[1]:
                return month, day
    return None


def period_prefix(period_type: str) -> str:
    return {
        "annual": "FY",
        "half_year": "HY",
        "quarter": "Q",
        "nine_months": "9M",
    }.get(period_type, "P")


def build_period_id(fiscal_year: int, period_type: str) -> str:
    return f"{period_prefix(period_type)}{fiscal_year}"


def build_periods(
    years: list[int],
    period_type: str,
    month_day: tuple[int, int] | None,
) -> list[dict[str, Any]]:
    """Build ordered period descriptors (latest period first as printed)."""
    periods: list[dict[str, Any]] = []
    for year in years:
        end_date = None
        if month_day is not None:
            month, day = month_day
            max_day = calendar.monthrange(year, month)[1]
            if day <= max_day:
                end_date = f"{year:04d}-{month:02d}-{day:02d}"
        periods.append(
            {
                "id": build_period_id(year, period_type),
                "fiscal_year": year,
                "period_type": period_type,
                "end_date": end_date,
                "is_calendar_year": bool(month_day == (12, 31)),
            }
        )
    return periods


def periods_comparable(period_a: dict[str, Any], period_b: dict[str, Any]) -> bool:
    """Return True when two periods can be compared as consecutive same-type periods.

    ``period_a`` is the current period and ``period_b`` the candidate prior
    period. Comparisons require the same period type (annual, half-year,
    quarter, nine months) and an immediately preceding fiscal year. Mixed
    period types and multi-year gaps are never treated as year-over-year
    comparable periods.
    """
    if period_a.get("period_type") != period_b.get("period_type"):
        return False
    year_a = period_a.get("fiscal_year")
    year_b = period_b.get("fiscal_year")
    if not isinstance(year_a, int) or not isinstance(year_b, int):
        return False
    return year_a - year_b == 1


def period_sort_key(period: dict[str, Any]) -> tuple[int, str, str]:
    """Canonical period ordering key: latest fiscal year first, then end date and id."""
    year = period.get("fiscal_year")
    year_value = year if isinstance(year, int) else 0
    return (year_value, str(period.get("end_date") or ""), str(period.get("id") or ""))


def sort_periods_canonical(periods: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return periods ordered latest-first independently of source column order."""
    return sorted(periods, key=period_sort_key, reverse=True)


def prior_comparable_period(period: dict[str, Any], candidates: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Find the prior fiscal year period of the same period type, if present."""
    for candidate in candidates:
        if periods_comparable(period, candidate):
            return candidate
    return None
