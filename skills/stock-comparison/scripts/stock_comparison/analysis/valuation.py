"""Valuation metrics from user-supplied market snapshots and normalized statements.

Conventions
-----------
- Market capitalization = share price x shares outstanding from the same
  snapshot (trading currency). A user-provided ``market_cap`` is compared for
  consistency and never overrides the computed value.
- Trailing P/E = share price / basic EPS of the aligned annual reporting
  period. Interim or partial-period EPS is never annualized and TTM earnings
  are not constructed; non-annual periods are skipped with a reason. Forward
  P/E requires an explicitly user-supplied ``forward_eps`` forecast.
- Earnings yield = annual basic EPS / share price (skipped for non-annual
  periods for the same reason as trailing P/E).
- P/B uses equity attributable to owners when available, otherwise total
  equity, divided by snapshot shares outstanding.
- P/S uses annual reporting-period revenue divided by snapshot shares
  outstanding; non-annual periods are skipped because partial-period revenue
  would overstate the multiple.
- Enterprise value = market capitalization + total debt - cash and cash
  equivalents. It is ``incomplete`` when total debt or cash is unavailable or
  when total debt was derived from partial components.
- EV/EBITDA uses EBITDA = reported operating income + positive depreciation
  and amortization magnitude from the same annual reporting period and
  reporting currency as enterprise value; D&A is never assumed to be zero or
  silently negated.
- Market amounts are converted to the reporting currency only with an explicit
  user-supplied FX record; otherwise the affected metric is skipped.
"""
from __future__ import annotations

import math
from typing import Any

from ..adapters.calculator_adapter import CalculatorAdapter
from ..adapters.financial_adapter import field_sources, get_field, get_value
from ..models import (
    COMPUTED,
    DISPLAY_CURRENCY,
    DISPLAY_MULTIPLE,
    DISPLAY_PERCENT,
    INCOMPLETE,
    SKIPPED,
    issue,
    make_entry,
)
from ..normalization.currency import convert_amount, normalize_currency
from ..registry import VALUATION_ORDER, describe_metric
from .comparison import build_comparison_row

_CURRENCY_METRICS = ("market_cap", "eps", "enterprise_value")


def _snapshot_source(snapshot: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "market_snapshot",
        "source": snapshot.get("source"),
        "observation_date": snapshot.get("observation_date"),
        "data_timestamp": snapshot.get("data_timestamp"),
    }


def _catalog(metric: str) -> dict[str, Any]:
    spec = describe_metric(metric)
    return {"display": spec["display"], "unit": spec["unit"], "label": spec["label"]}


def _skip(metric: str, reason: str, *, sources: list[dict[str, Any]] | None = None, inputs: dict[str, Any] | None = None, input_fields: list[str] | None = None, formula: str | None = None, extra: dict[str, Any] | None = None, status: str = SKIPPED) -> dict[str, Any]:
    spec = _catalog(metric)
    return make_entry(
        status,
        reason=reason,
        display=spec["display"],
        formula=formula,
        inputs=inputs or {},
        input_fields=input_fields or [],
        sources=sources or [],
        extra={"unit": spec["unit"], **(extra or {})},
    )


def _calc(
    metric: str,
    calculator: CalculatorAdapter,
    calculation: str,
    calc_inputs: dict[str, Any],
    *,
    formula: str,
    sources: list[dict[str, Any]],
    period_id: str | None,
    currency: str | None = None,
    conversion: dict[str, Any] | None = None,
    assumptions: list[str] | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    spec = _catalog(metric)
    envelope, error = calculator.safe_calculate(calculation, calc_inputs)
    if error is not None:
        return _skip(
            metric, error, sources=sources, inputs=calc_inputs, formula=formula,
            extra={**(extra or {}), "calculator": calculation},
        )
    value = envelope["result"].get("value") if envelope and isinstance(envelope.get("result"), dict) else None
    if value is None or not math.isfinite(float(value)):
        return _skip(metric, f"Calculation '{calculation}' did not return a finite value.", sources=sources, inputs=calc_inputs, formula=formula)
    return make_entry(
        COMPUTED,
        value=float(value),
        display=spec["display"],
        currency=currency,
        formula=envelope.get("formula") or formula,
        inputs=calc_inputs,
        input_fields=list(calc_inputs.keys()),
        periods_used=[period_id] if period_id else [],
        calculator=calculation,
        method="calculator",
        sources=sources,
        conversion=conversion,
        assumptions=list(envelope.get("assumptions") or []) + (assumptions or []),
        extra={"unit": spec["unit"], **(extra or {})},
    )


def _annual_requirement_reason(label: str, period_id: str, period_type: str) -> str:
    return (
        f"{label} requires an annual reporting period; the aligned period {period_id!r} is "
        f"{period_type!r}. Interim or partial-period amounts are not annualized and trailing "
        "twelve-month (TTM) figures are not constructed."
    )


def _price_in_reporting_currency(
    snapshot: dict[str, Any],
    reporting_currency: str | None,
    fx_rates: list[dict[str, Any]] | None,
) -> dict[str, Any]:
    price = snapshot["price"]
    price_currency = snapshot["currency"]
    if not reporting_currency:
        return {
            "status": "skipped",
            "value": None,
            "conversion": None,
            "reason": "Reporting currency is not identified in the financial statements; market price and statement values cannot be matched.",
        }
    result = convert_amount(price, price_currency, reporting_currency, fx_rates, label="share price")
    return result


def compute_valuation(
    ticker: str,
    analysis: dict[str, Any] | None,
    snapshot: dict[str, Any] | None,
    period_id: str | None,
    fx_rates: list[dict[str, Any]] | None,
    calculator: CalculatorAdapter,
) -> dict[str, Any]:
    """Compute valuation metric entries for one company."""
    if snapshot is None:
        reason = f"No market snapshot was supplied for {ticker}."
        metrics = {
            metric: _skip(metric, reason, formula=None)
            for metric in VALUATION_ORDER
        }
        return {
            "ticker": ticker,
            "status": SKIPPED,
            "reason": reason,
            "observation_date": None,
            "price": None,
            "currency": None,
            "shares_outstanding": None,
            "share_class": None,
            "source": None,
            "period": period_id,
            "metrics": metrics,
            "conversions": [],
            "issues": [],
        }

    issues: list[dict[str, Any]] = []
    metrics: dict[str, dict[str, Any]] = {}
    conversions: list[dict[str, Any]] = []
    price = snapshot["price"]
    price_currency = snapshot["currency"]
    shares = snapshot.get("shares_outstanding")
    observation_date = snapshot.get("observation_date")
    snapshot_source = _snapshot_source(snapshot)
    reporting_currency = ((analysis or {}).get("company") or {}).get("reporting_currency")
    company_name = snapshot.get("company_name")

    def fin_sources(statement: str, field: str) -> list[dict[str, Any]]:
        if not analysis or not period_id:
            return [snapshot_source]
        return [snapshot_source, *field_sources(analysis, statement, field, period_id)]

    # Market capitalization -------------------------------------------------
    market_cap_value: float | None = None
    if shares is None:
        metrics["market_cap"] = _skip(
            "market_cap",
            "Shares outstanding is unavailable in the market snapshot; market capitalization cannot be computed.",
            sources=[snapshot_source],
            formula="Market capitalization = Share price x Shares outstanding",
            extra={"observation_date": observation_date},
        )
    else:
        value = price * shares
        if not math.isfinite(value):
            metrics["market_cap"] = _skip(
                "market_cap", "Market capitalization calculation produced a non-finite value.",
                sources=[snapshot_source], formula="Market capitalization = Share price x Shares outstanding",
            )
        else:
            market_cap_value = value
            extra = {
                "observation_date": observation_date,
                "shares_outstanding": shares,
                "share_class": snapshot.get("share_class") or "unspecified",
                "price": price,
                "shares_outstanding_note": "Shares outstanding is taken from the same snapshot as the share price.",
            }
            provided = snapshot.get("market_cap_provided")
            if provided is not None:
                extra["reported_market_cap"] = provided
                tolerance = max(1.0, abs(provided) * 0.005)
                if abs(provided - value) > tolerance:
                    message = (
                        f"Market snapshot reported market_cap ({provided:,.2f} {price_currency}) differs from "
                        f"price x shares outstanding ({value:,.2f} {price_currency}); the computed value is used and "
                        "the reported value is preserved."
                    )
                    issues.append(issue(
                        "market_cap_mismatch", message, severity="warning", scope="market_snapshot",
                        ticker=ticker, field="market_cap",
                    ))
                    extra["reported_market_cap_note"] = "Provided market_cap differs from price x shares outstanding by more than 0.5%."
            metrics["market_cap"] = make_entry(
                COMPUTED,
                value=value,
                display=DISPLAY_CURRENCY,
                currency=price_currency,
                formula="Market capitalization = Share price x Shares outstanding",
                inputs={"price": price, "shares_outstanding": shares},
                input_fields=["price", "shares_outstanding"],
                periods_used=[],
                method="direct",
                sources=[snapshot_source],
                extra={"unit": "currency", **extra},
            )

    # Short-circuit metadata for statement-dependent metrics ----------------
    if analysis is None:
        statement_reason = "No financial statement data was supplied for this company."
        for metric in VALUATION_ORDER:
            if metric not in metrics:
                metrics[metric] = _skip(metric, statement_reason)
        return _bundle(ticker, snapshot, period_id, metrics, conversions, issues, company_name)

    if not period_id:
        statement_reason = "No reporting period is available for this company."
        for metric in VALUATION_ORDER:
            if metric not in metrics:
                metrics[metric] = _skip(metric, statement_reason)
        return _bundle(ticker, snapshot, period_id, metrics, conversions, issues, company_name)

    period_meta = next(
        (
            item for item in (analysis.get("periods") or [])
            if isinstance(item, dict) and item.get("id") == period_id
        ),
        {},
    )
    period_type = str(period_meta.get("period_type") or "unknown").strip().lower()
    annual_period = period_type == "annual"

    price_rep_result = _price_in_reporting_currency(snapshot, reporting_currency, fx_rates)
    if price_rep_result["status"] == "computed" and price_rep_result.get("conversion"):
        conversions.append({"ticker": ticker, "metric_context": "share_price", **price_rep_result["conversion"]})

    # EPS -------------------------------------------------------------------
    eps_value = get_value(analysis, "income_statement", "basic_eps", period_id)
    eps_field = get_field(analysis, "income_statement", "basic_eps")
    eps_sources = fin_sources("income_statement", "basic_eps")
    if eps_value is None:
        metrics["eps"] = _skip(
            "eps", f"Basic EPS (basic_eps) is unavailable for {period_id}.",
            sources=eps_sources, formula="Reported basic EPS",
            extra={"period": period_id, "statement": "income_statement", "field": "basic_eps"},
        )
    else:
        metrics["eps"] = make_entry(
            COMPUTED,
            value=eps_value,
            display=DISPLAY_CURRENCY,
            currency=reporting_currency,
            formula="Reported basic earnings per share (normalized by the Financial Statement Analyzer)",
            inputs={"basic_eps": eps_value},
            input_fields=["basic_eps"],
            periods_used=[period_id],
            method="direct",
            sources=eps_sources,
            extra={
                "unit": "currency_per_share",
                "period": period_id,
                "statement": "income_statement",
                "field": "basic_eps",
                "field_status": (eps_field or {}).get("status"),
                "note": "Basic EPS uses weighted-average shares over the reporting period; diluted EPS is not substituted.",
            },
        )
    eps_computed = metrics["eps"]["status"] == COMPUTED

    # Helper to build price-dependent ratio entries --------------------------
    def price_ready_reason() -> str | None:
        if price_rep_result["status"] != "computed":
            return price_rep_result["reason"]
        return None

    price_rep = price_rep_result.get("value")
    price_conversion = price_rep_result.get("conversion")

    # Trailing P/E ----------------------------------------------------------
    pe_formula = "P/E = Share price (reporting currency) / Basic EPS"
    if not annual_period:
        metrics["pe_ratio"] = _skip(
            "pe_ratio",
            _annual_requirement_reason("Trailing P/E", period_id, period_type),
            sources=eps_sources, formula=pe_formula,
            extra={"period": period_id, "period_type": period_type},
        )
    elif not eps_computed:
        metrics["pe_ratio"] = _skip(
            "pe_ratio", "Basic EPS is unavailable; trailing P/E is not computed.",
            sources=eps_sources, formula=pe_formula, extra={"period": period_id},
        )
    elif eps_value <= 0:
        metrics["pe_ratio"] = _skip(
            "pe_ratio",
            f"Trailing P/E is not meaningful with non-positive EPS ({eps_value:g}).",
            sources=eps_sources, formula=pe_formula,
            inputs={"earnings_per_share": eps_value}, extra={"period": period_id},
        )
    elif price_ready_reason():
        metrics["pe_ratio"] = _skip(
            "pe_ratio", price_ready_reason(), sources=eps_sources + [snapshot_source], formula=pe_formula,
        )
    else:
        metrics["pe_ratio"] = _calc(
            "pe_ratio", calculator, "pe_ratio",
            {"price_per_share": price_rep, "earnings_per_share": eps_value},
            formula=pe_formula, sources=eps_sources + [snapshot_source], period_id=period_id,
            conversion=price_conversion,
            assumptions=[
                "Trailing P/E uses reported basic EPS for the aligned annual reporting period and the snapshot share price; TTM earnings are not constructed.",
            ],
            extra={
                "period": period_id,
                "period_type": period_type,
                "earnings_basis": "reported annual basic EPS (TTM not constructed)",
                "observation_date": observation_date,
                "eps_period": period_id,
            },
        )

    # Forward P/E -----------------------------------------------------------
    forward_eps = snapshot.get("forward_eps")
    forward_formula = "Forward P/E = Share price (reporting currency) / User-supplied forward EPS"
    if forward_eps is None:
        metrics["forward_pe"] = _skip(
            "forward_pe",
            "No explicit forward EPS forecast was supplied; forward P/E is not computed and no forecast is invented.",
            sources=[snapshot_source], formula=forward_formula, extra={"period": period_id},
        )
    elif forward_eps <= 0:
        metrics["forward_pe"] = _skip(
            "forward_pe",
            f"Forward P/E is not meaningful with non-positive forward EPS ({forward_eps:g}).",
            sources=[snapshot_source], formula=forward_formula, inputs={"forward_eps": forward_eps},
            extra={"period": period_id},
        )
    elif price_ready_reason():
        metrics["forward_pe"] = _skip(
            "forward_pe", price_ready_reason(), sources=[snapshot_source], formula=forward_formula,
        )
    else:
        metrics["forward_pe"] = _calc(
            "forward_pe", calculator, "pe_ratio",
            {"price_per_share": price_rep, "earnings_per_share": forward_eps},
            formula=forward_formula, sources=[snapshot_source], period_id=None,
            conversion=price_conversion,
            assumptions=[
                "Forward P/E uses the user-supplied forward EPS forecast; the Skill never generates, annualizes or validates forecasts.",
                "The supplied forward EPS is interpreted in the financial reporting currency; the forecast is not FX-converted.",
            ],
            extra={
                "forecast_period": snapshot.get("forward_eps_period"),
                "forecast_source": snapshot.get("forward_eps_source") or "unknown",
                "observation_date": observation_date,
            },
        )

    # Earnings yield --------------------------------------------------------
    ey_formula = "Earnings yield = Basic EPS / Share price (reporting currency)"
    if not annual_period:
        metrics["earnings_yield"] = _skip(
            "earnings_yield",
            _annual_requirement_reason("Earnings yield", period_id, period_type),
            sources=eps_sources, formula=ey_formula,
            extra={"period": period_id, "period_type": period_type},
        )
    elif not eps_computed:
        metrics["earnings_yield"] = _skip(
            "earnings_yield", "Basic EPS is unavailable; earnings yield is not computed.",
            sources=eps_sources, formula=ey_formula, extra={"period": period_id},
        )
    elif price_ready_reason():
        metrics["earnings_yield"] = _skip(
            "earnings_yield", price_ready_reason(), sources=eps_sources + [snapshot_source], formula=ey_formula,
        )
    else:
        value = eps_value / price_rep
        metrics["earnings_yield"] = make_entry(
            COMPUTED,
            value=value,
            display=DISPLAY_PERCENT,
            formula=ey_formula,
            inputs={"earnings_per_share": eps_value, "price_per_share": price_rep},
            input_fields=["basic_eps", "price"],
            periods_used=[period_id],
            method="direct",
            sources=eps_sources + [snapshot_source],
            conversion=price_conversion,
            assumptions=[
                "Earnings yield is the inverse of annual-basis trailing P/E; negative values are possible for loss-making companies.",
                "TTM earnings are not constructed and interim periods are skipped.",
            ],
            extra={"unit": "ratio", "period": period_id, "period_type": period_type, "observation_date": observation_date},
        )

    # Book value, P/B -------------------------------------------------------
    equity_owners = get_value(analysis, "balance_sheet", "equity_attributable_to_owners", period_id)
    equity_total = get_value(analysis, "balance_sheet", "total_equity", period_id)
    if equity_owners is not None:
        book_equity, equity_field_name, equity_basis = equity_owners, "equity_attributable_to_owners", "equity_attributable_to_owners"
    elif equity_total is not None:
        book_equity, equity_field_name, equity_basis = equity_total, "total_equity", "total_equity"
    else:
        book_equity = None
    pb_formula = "P/B = Share price (reporting currency) / (Book equity / Shares outstanding)"
    if book_equity is None:
        metrics["pb_ratio"] = _skip(
            "pb_ratio",
            f"Book equity (equity attributable to owners or total equity) is unavailable for {period_id}.",
            sources=fin_sources("balance_sheet", "total_equity"), formula=pb_formula, extra={"period": period_id},
        )
    elif book_equity <= 0:
        metrics["pb_ratio"] = _skip(
            "pb_ratio",
            f"P/B is not meaningful with non-positive book equity ({book_equity:g}).",
            sources=fin_sources("balance_sheet", equity_field_name), formula=pb_formula,
            inputs={"book_equity": book_equity}, extra={"period": period_id},
        )
    elif shares is None:
        metrics["pb_ratio"] = _skip(
            "pb_ratio", "Shares outstanding is unavailable; book value per share cannot be computed.",
            sources=fin_sources("balance_sheet", equity_field_name) + [snapshot_source], formula=pb_formula,
        )
    elif price_ready_reason():
        metrics["pb_ratio"] = _skip(
            "pb_ratio", price_ready_reason(),
            sources=fin_sources("balance_sheet", equity_field_name) + [snapshot_source], formula=pb_formula,
        )
    else:
        bvps = book_equity / shares
        metrics["pb_ratio"] = _calc(
            "pb_ratio", calculator, "pb_ratio",
            {"price_per_share": price_rep, "book_value_per_share": bvps},
            formula=pb_formula,
            sources=fin_sources("balance_sheet", equity_field_name) + [snapshot_source],
            period_id=period_id, conversion=price_conversion,
            assumptions=[
                "Book value per share uses the reporting-period book equity divided by snapshot shares outstanding.",
            ],
            extra={
                "period": period_id, "observation_date": observation_date,
                "equity_basis": equity_basis, "book_equity": book_equity,
                "shares_outstanding": shares,
            },
        )

    # P/S -------------------------------------------------------------------
    revenue = get_value(analysis, "income_statement", "revenue", period_id)
    ps_formula = "P/S = Share price (reporting currency) / (Revenue / Shares outstanding)"
    if not annual_period:
        metrics["ps_ratio"] = _skip(
            "ps_ratio",
            _annual_requirement_reason("P/S", period_id, period_type),
            sources=fin_sources("income_statement", "revenue"), formula=ps_formula,
            extra={"period": period_id, "period_type": period_type},
        )
    elif revenue is None:
        metrics["ps_ratio"] = _skip(
            "ps_ratio", f"Revenue is unavailable for {period_id}.",
            sources=fin_sources("income_statement", "revenue"), formula=ps_formula, extra={"period": period_id},
        )
    elif revenue <= 0:
        metrics["ps_ratio"] = _skip(
            "ps_ratio", f"P/S is not meaningful with non-positive revenue ({revenue:g}).",
            sources=fin_sources("income_statement", "revenue"), formula=ps_formula,
            inputs={"revenue": revenue}, extra={"period": period_id},
        )
    elif shares is None:
        metrics["ps_ratio"] = _skip(
            "ps_ratio", "Shares outstanding is unavailable; sales per share cannot be computed.",
            sources=fin_sources("income_statement", "revenue") + [snapshot_source], formula=ps_formula,
        )
    elif price_ready_reason():
        metrics["ps_ratio"] = _skip(
            "ps_ratio", price_ready_reason(),
            sources=fin_sources("income_statement", "revenue") + [snapshot_source], formula=ps_formula,
        )
    else:
        sales_per_share = revenue / shares
        metrics["ps_ratio"] = _calc(
            "ps_ratio", calculator, "ps_ratio",
            {"price_per_share": price_rep, "sales_per_share": sales_per_share},
            formula=ps_formula,
            sources=fin_sources("income_statement", "revenue") + [snapshot_source],
            period_id=period_id, conversion=price_conversion,
            assumptions=[
                "Sales per share uses annual reporting-period revenue divided by snapshot shares outstanding; "
                "revenue and the snapshot date cover different measurement dates.",
                "Interim revenue is not annualized and TTM revenue is not constructed.",
            ],
            extra={
                "period": period_id, "period_type": period_type,
                "observation_date": observation_date,
                "revenue": revenue, "shares_outstanding": shares,
            },
        )

    # Enterprise value ------------------------------------------------------
    ev_formula = "Enterprise value = Market capitalization + Total debt - Cash and cash equivalents"
    debt_field = get_field(analysis, "balance_sheet", "total_debt")
    debt_value = get_value(analysis, "balance_sheet", "total_debt", period_id)
    cash_value = get_value(analysis, "balance_sheet", "cash_and_cash_equivalents", period_id)
    debt_sources = fin_sources("balance_sheet", "total_debt")
    cash_sources = fin_sources("balance_sheet", "cash_and_cash_equivalents")
    ev_value: float | None = None
    ev_incomplete = False
    ev_reason: str | None = None
    if market_cap_value is None:
        ev_reason = "Market capitalization is unavailable; enterprise value cannot be computed."
        metrics["enterprise_value"] = _skip(
            "enterprise_value", ev_reason, sources=[snapshot_source], formula=ev_formula, extra={"period": period_id},
        )
    elif debt_value is None:
        ev_incomplete = True
        ev_reason = f"Total debt is unavailable for {period_id}; enterprise value is not computed from incomplete debt information."
        metrics["enterprise_value"] = _skip(
            "enterprise_value", ev_reason, sources=debt_sources, formula=ev_formula,
            extra={"period": period_id}, status=INCOMPLETE,
        )
    elif debt_field is not None and debt_field.get("incomplete"):
        ev_incomplete = True
        missing_components = ", ".join(debt_field.get("missing_components") or []) or "unspecified component(s)"
        ev_reason = (
            f"Total debt is incomplete (derived from reported components only; missing: {missing_components}); "
            "enterprise value is not computed from incomplete debt information."
        )
        metrics["enterprise_value"] = _skip(
            "enterprise_value", ev_reason, sources=debt_sources, formula=ev_formula,
            extra={"period": period_id, "missing_debt_components": debt_field.get("missing_components")},
            status=INCOMPLETE,
        )
    elif cash_value is None:
        ev_incomplete = True
        ev_reason = f"Cash and cash equivalents is unavailable for {period_id}; enterprise value is not computed from incomplete cash information."
        metrics["enterprise_value"] = _skip(
            "enterprise_value", ev_reason, sources=cash_sources, formula=ev_formula,
            extra={"period": period_id}, status=INCOMPLETE,
        )
    else:
        if not reporting_currency:
            ev_reason = "Reporting currency is not identified in the financial statements; enterprise value cannot be converted consistently."
            metrics["enterprise_value"] = _skip(
                "enterprise_value", ev_reason, sources=[snapshot_source] + debt_sources + cash_sources, formula=ev_formula,
            )
        else:
            market_cap_conversion = convert_amount(
                market_cap_value, price_currency, reporting_currency, fx_rates, label="market capitalization",
            )
            if market_cap_conversion["status"] != "computed":
                ev_reason = market_cap_conversion["reason"]
                metrics["enterprise_value"] = _skip(
                    "enterprise_value", ev_reason, sources=[snapshot_source] + debt_sources + cash_sources, formula=ev_formula,
                )
            else:
                market_cap_rep = market_cap_conversion["value"]
                ev_value = market_cap_rep + debt_value - cash_value
                conversion = market_cap_conversion.get("conversion")
                if conversion:
                    conversions.append({"ticker": ticker, "metric_context": "market_cap", **conversion})
                metrics["enterprise_value"] = make_entry(
                    COMPUTED,
                    value=ev_value,
                    display=DISPLAY_CURRENCY,
                    currency=reporting_currency,
                    formula=ev_formula,
                    inputs={
                        "market_capitalization_reporting_currency": market_cap_rep,
                        "total_debt": debt_value,
                        "cash_and_cash_equivalents": cash_value,
                    },
                    input_fields=["price", "shares_outstanding", "total_debt", "cash_and_cash_equivalents"],
                    periods_used=[period_id],
                    method="direct",
                    sources=[snapshot_source] + debt_sources + cash_sources,
                    conversion=conversion,
                    assumptions=[
                        "Enterprise value uses snapshot market capitalization and period-end balance sheet debt and cash.",
                        "Short-term investments, lease liabilities and non-controlling interests are not adjusted.",
                    ],
                    extra={
                        "unit": "currency",
                        "period": period_id,
                        "period_type": period_type,
                        "observation_date": observation_date,
                        "market_cap_original": {"value": market_cap_value, "currency": price_currency},
                        "reported_total_debt": debt_value,
                        "cash_and_cash_equivalents": cash_value,
                        "field_status": {
                            "total_debt": (debt_field or {}).get("status"),
                            "cash_and_cash_equivalents": (get_field(analysis, "balance_sheet", "cash_and_cash_equivalents") or {}).get("status"),
                        },
                    },
                )

    # EV/EBITDA -------------------------------------------------------------
    ev_ebitda_formula = "EV/EBITDA = Enterprise value / (Operating income + Depreciation and amortization)"
    operating_income = get_value(analysis, "income_statement", "operating_income", period_id)
    depreciation = get_value(analysis, "cash_flow", "depreciation_and_amortization", period_id)
    oi_sources = fin_sources("income_statement", "operating_income")
    da_sources = fin_sources("cash_flow", "depreciation_and_amortization")
    if ev_value is None:
        metrics["ev_ebitda"] = _skip(
            "ev_ebitda",
            "Enterprise value is unavailable" + (f" ({ev_reason})" if ev_reason else "."),
            sources=[snapshot_source] + oi_sources + da_sources,
            formula=ev_ebitda_formula,
            extra={"period": period_id},
            status=INCOMPLETE if ev_incomplete else SKIPPED,
        )
    elif operating_income is None or depreciation is None:
        missing = []
        if operating_income is None:
            missing.append("operating_income")
        if depreciation is None:
            missing.append("depreciation_and_amortization")
        metrics["ev_ebitda"] = _skip(
            "ev_ebitda",
            f"EBITDA cannot be computed because {', '.join(missing)} is unavailable for {period_id}; "
            "depreciation and amortization is not assumed to be zero.",
            sources=oi_sources + da_sources, formula=ev_ebitda_formula,
            input_fields=missing, extra={"period": period_id},
        )
    elif depreciation < 0:
        metrics["ev_ebitda"] = _skip(
            "ev_ebitda",
            f"depreciation_and_amortization is negative ({depreciation:g}); EBITDA requires a positive "
            "D&A add-back magnitude and is not computed.",
            sources=oi_sources + da_sources + [snapshot_source],
            formula=ev_ebitda_formula,
            inputs={"operating_income": operating_income, "depreciation_and_amortization": depreciation},
            extra={"period": period_id},
        )
    elif not annual_period:
        metrics["ev_ebitda"] = _skip(
            "ev_ebitda",
            _annual_requirement_reason("EV/EBITDA", period_id, period_type),
            sources=oi_sources + da_sources + [snapshot_source],
            formula=ev_ebitda_formula,
            extra={"period": period_id, "period_type": period_type},
        )
    else:
        ebitda = operating_income + depreciation
        if ebitda <= 0:
            metrics["ev_ebitda"] = _skip(
                "ev_ebitda",
                f"EV/EBITDA is not meaningful with non-positive EBITDA ({ebitda:g}).",
                sources=oi_sources + da_sources + [snapshot_source], formula=ev_ebitda_formula,
                inputs={"operating_income": operating_income, "depreciation_and_amortization": depreciation, "ebitda": ebitda},
                extra={"period": period_id},
            )
        else:
            metrics["ev_ebitda"] = _calc(
                "ev_ebitda", calculator, "ev_ebitda",
                {"enterprise_value": ev_value, "ebitda": ebitda},
                formula=ev_ebitda_formula,
                sources=oi_sources + da_sources + [snapshot_source],
                period_id=period_id,
                assumptions=[
                    "EBITDA = reported operating income (EBIT proxy) + reported positive depreciation and amortization magnitude from the same reporting period and reporting currency as enterprise value.",
                    "EBITDA is an annual-period flow; TTM EBITDA is not constructed.",
                ],
                extra={
                    "period": period_id,
                    "period_type": period_type,
                    "denominator_currency": reporting_currency,
                    "observation_date": observation_date,
                    "operating_income": operating_income,
                    "depreciation_and_amortization": depreciation,
                    "ebitda": ebitda,
                },
            )

    return _bundle(ticker, snapshot, period_id, metrics, conversions, issues, company_name)


def _bundle(
    ticker: str,
    snapshot: dict[str, Any],
    period_id: str | None,
    metrics: dict[str, dict[str, Any]],
    conversions: list[dict[str, Any]],
    issues: list[dict[str, Any]],
    company_name: str | None,
) -> dict[str, Any]:
    ordered = {metric: metrics.get(metric) or _skip(metric, "Valuation metric was not computed.") for metric in VALUATION_ORDER}
    status = COMPUTED if any(entry.get("status") == COMPUTED for entry in ordered.values()) else SKIPPED
    return {
        "ticker": ticker,
        "company_name": company_name,
        "status": status,
        "observation_date": snapshot.get("observation_date"),
        "price": snapshot.get("price"),
        "currency": snapshot.get("currency"),
        "shares_outstanding": snapshot.get("shares_outstanding"),
        "share_class": snapshot.get("share_class") or "unspecified",
        "source": snapshot.get("source"),
        "data_timestamp": snapshot.get("data_timestamp"),
        "period": period_id,
        "metrics": ordered,
        "conversions": conversions,
        "issues": issues,
    }


def invalid_snapshot_valuation(ticker: str, reason: str, snapshot: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return a valuation bundle whose metrics are marked invalid_input."""
    metrics = {metric: _skip(metric, reason, status="invalid_input") for metric in VALUATION_ORDER}
    return {
        "ticker": ticker,
        "company_name": (snapshot or {}).get("company_name"),
        "status": "invalid_input",
        "reason": reason,
        "observation_date": (snapshot or {}).get("observation_date"),
        "price": (snapshot or {}).get("price"),
        "currency": (snapshot or {}).get("currency"),
        "shares_outstanding": (snapshot or {}).get("shares_outstanding"),
        "share_class": (snapshot or {}).get("share_class") or "unspecified",
        "source": (snapshot or {}).get("source"),
        "data_timestamp": (snapshot or {}).get("data_timestamp"),
        "period": None,
        "metrics": metrics,
        "conversions": [],
        "issues": [],
    }


def compare_valuation(
    metrics_by_company: dict[str, dict[str, Any]],
    *,
    companies: list[str],
    accounting_standards: dict[str, str | None],
    periods_by_company: dict[str, str | None],
    periods_aligned: bool,
    period_reason: str | None,
    comparison_currency: str | None,
    fx_rates: list[dict[str, Any]] | None,
    observation_dates: dict[str, str | None] | None = None,
) -> dict[str, dict[str, Any]]:
    """Build comparison rows for every valuation metric."""
    dates = observation_dates or {}
    present_dates = sorted({date for date in dates.values() if date})
    date_caveat = None
    if len(present_dates) > 1:
        detail = ", ".join(f"{t}={dates.get(t)}" for t in companies)
        date_caveat = (
            f"Market snapshot observation dates differ ({detail}); valuation multiples are measured at "
            "different points in time."
        )
    rows: dict[str, dict[str, Any]] = {}
    for metric in VALUATION_ORDER:
        entries = {ticker: (metrics_by_company.get(ticker) or {}).get("metrics", {}).get(metric) for ticker in companies}
        clean_entries = {ticker: entry for ticker, entry in entries.items() if entry is not None}
        statement_dependent = metric != "market_cap"
        rows[metric] = build_comparison_row(
            metric,
            clean_entries,
            companies=companies,
            currency_metric=metric in _CURRENCY_METRICS,
            comparison_currency=comparison_currency,
            fx_rates=fx_rates,
            accounting_standards=accounting_standards,
            periods_by_company=periods_by_company,
            periods_aligned=periods_aligned if statement_dependent else True,
            period_reason=period_reason if statement_dependent else None,
            extra_caveats=[date_caveat] if date_caveat and statement_dependent else None,
            accounting_relevant=statement_dependent,
        )
    return rows
