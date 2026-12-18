#!/usr/bin/env python3
"""Command-line entry point for the Financial Calculator Skill.

Examples
--------
    python calculate.py --list
    python calculate.py --describe npv
    python calculate.py --input '{"calculation": "npv", "inputs": {"cash_flows": [-100, 60, 60], "rate": 0.10}}'
    python calculate.py --input '{"calculation": "npv", "inputs": {"cash_flows": [-100, 60, 60], "rate": 10}, "rate_unit": "percent"}'
    echo '{"calculation": "wacc", "inputs": {...}}' | python calculate.py

All results are printed as JSON on stdout. Exit codes: 0 success,
1 calculation error, 2 usage or JSON parsing error.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from financial_calculator import (  # noqa: E402
    CATEGORIES,
    CalculationError,
    Calculator,
    describe_calculation,
    list_calculations,
    list_specs,
)


def _emit(payload: dict) -> None:
    print(json.dumps(payload, indent=2, ensure_ascii=False))


def _fail(error_type: str, message: str, *, hint: str | None = None, details: dict | None = None, code: int = 2) -> int:
    error = {"type": error_type, "message": message}
    if hint:
        error["hint"] = hint
    if details:
        error["details"] = details
    _emit({"ok": False, "error": error})
    return code


def _read_request(args: argparse.Namespace) -> str | None:
    if args.input is not None:
        return args.input
    if args.input_file is not None:
        with open(args.input_file, "r", encoding="utf-8") as handle:
            return handle.read()
    if not sys.stdin.isatty():
        return sys.stdin.read()
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="calculate.py",
        description="Financial Calculator Skill: JSON in, JSON out.",
    )
    parser.add_argument("--list", action="store_true", help="List available calculations.")
    parser.add_argument("--json", action="store_true", help="With --list, print full metadata as JSON.")
    parser.add_argument("--category", choices=list(CATEGORIES), help="With --list, restrict to one category.")
    parser.add_argument("--describe", metavar="NAME", help="Print metadata for one calculation as JSON.")
    parser.add_argument("--input", metavar="JSON", help="JSON request string.")
    parser.add_argument("--input-file", metavar="PATH", help="Path to a JSON request file (use - for stdin).")
    parser.add_argument("--rate-unit", choices=["decimal", "percent"], help="Explicit rate unit for all rate parameters.")
    args = parser.parse_args(argv)

    if args.list:
        if args.json:
            _emit({"ok": True, "calculations": list_specs(args.category)})
        else:
            names = list_calculations(args.category)
            _emit({"ok": True, "count": len(names), "calculations": names})
        return 0

    if args.describe:
        try:
            _emit({"ok": True, "calculation": describe_calculation(args.describe)})
        except CalculationError as exc:
            return _fail(exc.error_type, exc.message, hint=exc.hint, details=exc.details, code=1)
        return 0

    raw = _read_request(args)
    if raw is None or not raw.strip():
        return _fail(
            "usage_error",
            "No request provided. Use --input, --input-file, stdin, --list or --describe.",
        )
    try:
        request = json.loads(raw)
    except json.JSONDecodeError as exc:
        return _fail("usage_error", f"Invalid JSON request: {exc}")
    if not isinstance(request, dict):
        return _fail("usage_error", "The JSON request must be an object.")
    if "calculation" not in request or "inputs" not in request:
        return _fail(
            "usage_error",
            "The JSON request must contain 'calculation' and 'inputs'.",
            hint='Example: {"calculation": "npv", "inputs": {"cash_flows": [-100, 60, 60], "rate": 0.10}}',
        )
    inputs = request["inputs"]
    if not isinstance(inputs, dict):
        return _fail("usage_error", "'inputs' must be a JSON object.")
    rate_unit = args.rate_unit if args.rate_unit is not None else request.get("rate_unit")
    if rate_unit is not None and not isinstance(rate_unit, str):
        return _fail("usage_error", "'rate_unit' must be the string 'decimal' or 'percent'.")

    try:
        envelope = Calculator.calculate(request["calculation"], inputs, rate_unit=rate_unit)
    except CalculationError as exc:
        return _fail(exc.error_type, exc.message, hint=exc.hint, details=exc.details, code=1)
    _emit({"ok": True, **envelope})
    return 0


if __name__ == "__main__":
    sys.exit(main())
