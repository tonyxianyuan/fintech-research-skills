"""Date parsing and reporting-period alignment helpers."""
from __future__ import annotations

import datetime as _dt
from typing import Any

from ..models import InputValidationError


def parse_date(value: Any, field: str = "date") -> _dt.date:
    """Parse a date supplied as a date/datetime object or common string format."""
    if isinstance(value, _dt.datetime):
        return value.date()
    if isinstance(value, _dt.date):
        return value
    if value is None:
        raise InputValidationError(
            f"Missing date for field '{field}'.",
            code="invalid_date",
            details={"field": field},
        )
    text = str(value).strip()
    if not text:
        raise InputValidationError(
            f"Missing date for field '{field}'.",
            code="invalid_date",
            details={"field": field},
        )
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%Y%m%d"):
        try:
            return _dt.datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise InputValidationError(
        f"Unrecognized date format for '{field}': {value!r}. Use YYYY-MM-DD.",
        code="invalid_date",
        details={"field": field, "value": value},
    )


def date_to_iso(value: Any, field: str = "date") -> str:
    return parse_date(value, field).isoformat()


def _period_summary(period: dict[str, Any] | None) -> dict[str, Any] | None:
    if not period:
        return None
    return {
        "id": period.get("id"),
        "fiscal_year": period.get("fiscal_year"),
        "period_type": period.get("period_type"),
        "end_date": period.get("end_date"),
    }


def align_period(
    company_periods: dict[str, list[dict[str, Any]]],
    requested_period: str | None = None,
) -> dict[str, Any]:
    """Select one comparable reporting period across companies.

    When ``requested_period`` is omitted the latest period id common to every
    company that supplied financial data is selected. Missing or incompatible
    periods produce an explicit ``not_aligned`` record instead of a silent
    fallback.
    """
    companies = list(company_periods.keys())
    if requested_period is not None:
        if not isinstance(requested_period, str) or not requested_period.strip():
            raise InputValidationError(
                "period must be a non-empty period identifier such as 'FY2025'.",
                code="invalid_period",
            )
        requested_period = requested_period.strip()
        if not any(_period_summary(p) for periods in company_periods.values() for p in periods):
            raise InputValidationError(
                f"Requested period '{requested_period}' cannot be checked because no financial periods were supplied.",
                code="invalid_period",
            )
        found_any = any(
            any(p.get("id") == requested_period for p in periods) for periods in company_periods.values()
        )
        if not found_any:
            available = sorted({
                str(p.get("id")) for periods in company_periods.values() for p in periods
            })
            raise InputValidationError(
                f"Requested period '{requested_period}' is not available in any supplied financial dataset.",
                code="period_unknown",
                hint=f"Available periods include: {', '.join(available) or 'none'}.",
                details={"period": requested_period, "available": available},
            )

    period_by_company: dict[str, dict[str, Any] | None] = {}
    missing_companies: list[str] = []
    for ticker in companies:
        periods = company_periods.get(ticker) or []
        if requested_period is not None:
            match = next((p for p in periods if p.get("id") == requested_period), None)
            period_by_company[ticker] = _period_summary(match)
            if match is None:
                missing_companies.append(ticker)
            continue
        period_by_company[ticker] = None

    selected: str | None = None
    if requested_period is not None:
        selected = requested_period
    else:
        non_empty = [periods for periods in company_periods.values() if periods]
        if non_empty and len(non_empty) == len(companies):
            common: set[str] | None = None
            for periods in company_periods.values():
                ids = {str(p.get("id")) for p in periods}
                common = ids if common is None else common & ids
            common = common or set()
            if common:
                for period in company_periods[companies[0]]:
                    pid = str(period.get("id"))
                    if pid in common:
                        selected = pid
                        break
            for ticker in companies:
                periods = company_periods.get(ticker) or []
                if selected is None:
                    latest = periods[0] if periods else None
                    period_by_company[ticker] = _period_summary(latest)
                else:
                    match = next((p for p in periods if p.get("id") == selected), None)
                    period_by_company[ticker] = _period_summary(match)
        else:
            for ticker in companies:
                periods = company_periods.get(ticker) or []
                period_by_company[ticker] = _period_summary(periods[0]) if periods else None

    missing_companies = [t for t, summary in period_by_company.items() if summary is None]
    if selected is not None and not missing_companies:
        aligned = True
        reason = None
    else:
        aligned = False
        if requested_period is not None:
            reason = (
                f"Requested period '{requested_period}' is unavailable for: {', '.join(missing_companies)}."
                if missing_companies
                else f"Requested period '{requested_period}' is unavailable."
            )
        elif not any(company_periods.values()):
            reason = "No financial reporting periods are available."
        else:
            available_text = "; ".join(
                f"{ticker}: {', '.join(str(p.get('id')) for p in (company_periods.get(ticker) or [])) or 'none'}"
                for ticker in companies
            )
            reason = f"No common reporting period across companies ({available_text})."

    end_dates = {
        ticker: summary.get("end_date") if summary else None
        for ticker, summary in period_by_company.items()
    }
    year_ends = {str(value)[5:] for value in end_dates.values() if value}
    if aligned and len(year_ends) == 1:
        fiscal_year_end_aligned: bool | None = True
    elif aligned and len(year_ends) > 1:
        fiscal_year_end_aligned = False
    else:
        fiscal_year_end_aligned = None

    note = None
    if aligned and fiscal_year_end_aligned is False:
        note = (
            "Fiscal year ends differ across companies: "
            + ", ".join(f"{ticker}={value or 'unknown'}" for ticker, value in end_dates.items())
            + "; annual periods cover different calendar windows."
        )

    return {
        "status": "aligned" if aligned else "not_aligned",
        "period": selected,
        "reason": reason,
        "companies": period_by_company,
        "missing_companies": missing_companies if not aligned else [],
        "fiscal_year_end_aligned": fiscal_year_end_aligned,
        "note": note,
    }
