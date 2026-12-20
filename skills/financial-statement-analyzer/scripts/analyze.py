#!/usr/bin/env python3
"""Command-line entry point for the Financial Statement Analyzer Skill.

Examples:
    python skills/financial-statement-analyzer/scripts/analyze.py --input annual_report.pdf
    python skills/financial-statement-analyzer/scripts/analyze.py --input statements.xlsx --format markdown --output report.md

Without ``--output`` the report content is printed to stdout. With ``--output``
the content is written to the file and a JSON status object is printed.
Errors are printed as ``{"ok": false, "error": {...}}`` with exit code 1
(analysis/validation error) or 2 (usage error from argparse).
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

_SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from financial_statement_analyzer import FinancialStatementAnalyzer  # noqa: E402
from financial_statement_analyzer.analysis.report_builder import build_json, build_markdown  # noqa: E402
from financial_statement_analyzer.models import FinancialStatementAnalyzerError  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="analyze.py",
        description="Analyze US or Hong Kong financial statements (PDF, XLSX, CSV, JSON) and produce structured JSON or a Markdown report.",
    )
    parser.add_argument("--input", required=True, help="Path to a financial statement or annual report file.")
    parser.add_argument(
        "--format",
        choices=("json", "markdown"),
        default="json",
        help="Output format (default: json).",
    )
    parser.add_argument("--output", help="Optional output file path. When omitted, output is printed to stdout.")
    parser.add_argument("--company", help="Optional company name override.")
    parser.add_argument("--ticker", help="Optional stock ticker override (never guessed from the file name).")
    parser.add_argument("--market", choices=("US", "HK"), help="Optional listing market override.")
    parser.add_argument("--currency", help="Optional reporting currency override (USD, HKD, CNY); conflicting overrides are rejected because no FX conversion is performed.")
    parser.add_argument(
        "--balance-basis",
        choices=("average", "ending"),
        default="average",
        help="Balance convention for ROA/ROE/turnover/DuPont (default: average; requires consecutive prior balances).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        analyzer = FinancialStatementAnalyzer(balance_basis=args.balance_basis)
        result = analyzer.analyze(
            args.input,
            company_name=args.company,
            ticker=args.ticker,
            listing_market=args.market,
            currency=args.currency,
            balance_basis=args.balance_basis,
        )
        content = build_json(result) if args.format == "json" else build_markdown(result)
    except FinancialStatementAnalyzerError as exc:
        print(json.dumps({"ok": False, "error": exc.to_dict()}, ensure_ascii=False, indent=2))
        return 1
    except Exception as exc:  # unexpected failure must stay structured for callers
        print(json.dumps(
            {"ok": False, "error": {"type": type(exc).__name__, "code": "unexpected_error", "message": str(exc), "hint": None, "details": {}}},
            ensure_ascii=False, indent=2,
        ))
        return 1

    if args.output:
        output_path = pathlib.Path(args.output)
        try:
            if output_path.parent and not output_path.parent.exists():
                output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(content, encoding="utf-8")
        except OSError as exc:
            print(json.dumps(
                {"ok": False, "error": {"type": "OutputWriteError", "code": "output_write_error", "message": str(exc), "hint": None, "details": {}}},
                ensure_ascii=False, indent=2,
            ))
            return 1
        print(json.dumps({"ok": True, "format": args.format, "output": str(output_path)}, ensure_ascii=False))
        return 0

    sys.stdout.write(content if content.endswith("\n") else content + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
