#!/usr/bin/env python3
"""Command-line entry point for the Stock Comparison Skill.

Examples:
    python skills/stock-comparison/scripts/compare.py --config comparison.json
    python skills/stock-comparison/scripts/compare.py --config comparison.json --format markdown --output report.md

The configuration file supplies ``companies`` plus local paths or in-memory
records for ``financial_data`` and ``market_data``. Relative paths inside the
configuration are resolved against the configuration file's directory. No
market data is fetched and no network request is made.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

_SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from stock_comparison import (  # noqa: E402
    StockComparisonError,
    StockComparator,
    build_json,
    build_markdown,
)
from stock_comparison.models import InputValidationError  # noqa: E402

_ALLOWED_CONFIG_KEYS = (
    "companies", "financial_data", "market_data", "mode", "period",
    "comparison_currency", "risk_free_rate", "options", "format", "output", "licensing",
)
_PATH_FIELDS = ("prices", "benchmarks")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="compare.py",
        description="Compare US and Hong Kong listed companies using local financial statements and market data (offline).",
    )
    parser.add_argument("--config", required=True, help="Path to a comparison configuration JSON file.")
    parser.add_argument(
        "--format",
        choices=("json", "markdown"),
        default=None,
        help="Output format (default: config 'format' or json).",
    )
    parser.add_argument("--output", help="Optional output file path. When omitted, output is printed to stdout.")
    return parser


def _resolve_value(value, base_dir: pathlib.Path):
    if isinstance(value, str):
        text = value.strip()
        if not text or text.startswith("{") or text.startswith("["):
            return value
        path = pathlib.Path(value)
        if path.is_absolute():
            return value
        return str(base_dir / path)
    if isinstance(value, pathlib.Path):
        path = value if value.is_absolute() else base_dir / value
        return str(path)
    return value


def _resolve_mapping(mapping, base_dir: pathlib.Path):
    if not isinstance(mapping, dict):
        return mapping
    return {key: _resolve_value(value, base_dir) for key, value in mapping.items()}


def _resolve_config_paths(config: dict, base_dir: pathlib.Path) -> dict:
    resolved = dict(config)
    if isinstance(resolved.get("output"), str) and not pathlib.Path(resolved["output"]).is_absolute():
        resolved["output"] = str(base_dir / resolved["output"])
    if isinstance(resolved.get("financial_data"), dict):
        resolved["financial_data"] = _resolve_mapping(resolved["financial_data"], base_dir)
    market = resolved.get("market_data")
    if isinstance(market, dict):
        market = dict(market)
        if isinstance(market.get("snapshots"), str):
            market["snapshots"] = _resolve_value(market["snapshots"], base_dir)
        for field in _PATH_FIELDS:
            if isinstance(market.get(field), dict):
                market[field] = _resolve_mapping(market[field], base_dir)
        resolved["market_data"] = market
    return resolved


def load_config(path: str | pathlib.Path) -> dict:
    config_path = pathlib.Path(path)
    if not config_path.is_file():
        raise InputValidationError(f"Configuration file not found: {config_path}", code="config_not_found")
    try:
        payload = json.loads(config_path.read_text(encoding="utf-8-sig"))
    except (json.JSONDecodeError, UnicodeDecodeError, OSError) as exc:
        raise InputValidationError(f"Could not read configuration file '{config_path.name}': {exc}", code="invalid_config") from exc
    if not isinstance(payload, dict):
        raise InputValidationError("Configuration file must contain a JSON object.", code="invalid_config")
    unknown = sorted(set(payload) - set(_ALLOWED_CONFIG_KEYS))
    if unknown:
        raise InputValidationError(
            f"Unknown configuration key(s): {', '.join(unknown)}.",
            code="invalid_config",
            hint=f"Allowed keys: {', '.join(_ALLOWED_CONFIG_KEYS)}.",
        )
    if "companies" not in payload:
        raise InputValidationError("Configuration file requires a 'companies' list.", code="invalid_config")
    return _resolve_config_paths(payload, config_path.resolve().parent)


def run_config(config: dict, *, output_format: str | None = None) -> tuple[str, str]:
    fmt = output_format or config.get("format") or "json"
    if fmt not in ("json", "markdown"):
        raise InputValidationError(f"Unsupported output format '{fmt}'. Use 'json' or 'markdown'.", code="invalid_config")
    market_data = dict(config.get("market_data") or {}) if isinstance(config.get("market_data"), dict) else config.get("market_data")
    licensing = config.get("licensing")
    if licensing is not None:
        if market_data is None:
            market_data = {"licensing": licensing}
        elif isinstance(market_data, dict):
            market_data = dict(market_data)
            if "licensing" in market_data:
                existing = market_data["licensing"]
                existing_list = existing if isinstance(existing, list) else [existing]
                new_list = licensing if isinstance(licensing, list) else [licensing]
                market_data["licensing"] = [*existing_list, *new_list]
            else:
                market_data["licensing"] = licensing
    result = StockComparator().compare(
        companies=config.get("companies"),
        financial_data=config.get("financial_data"),
        market_data=market_data,
        mode=config.get("mode", "auto"),
        period=config.get("period"),
        comparison_currency=config.get("comparison_currency"),
        risk_free_rate=config.get("risk_free_rate"),
        options=config.get("options"),
    )
    content = build_json(result) if fmt == "json" else build_markdown(result)
    return fmt, content


def _fail(error: dict, code: int = 1) -> int:
    print(json.dumps({"ok": False, "error": error}, ensure_ascii=False, indent=2))
    return code


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        config = load_config(args.config)
        fmt, content = run_config(config, output_format=args.format)
    except StockComparisonError as exc:
        return _fail(exc.to_dict())
    except Exception as exc:  # unexpected failure stays structured for callers
        return _fail({
            "type": type(exc).__name__,
            "code": "unexpected_error",
            "message": str(exc),
            "hint": None,
            "details": {},
        })

    output_path = args.output or config.get("output")
    if output_path:
        path = pathlib.Path(output_path)
        try:
            if path.parent and not path.parent.exists():
                path.parent.mkdir(parents=True, exist_ok=True)
            text = content if content.endswith("\n") else content + "\n"
            path.write_text(text, encoding="utf-8")
        except OSError as exc:
            return _fail({
                "type": "OutputWriteError",
                "code": "output_write_error",
                "message": str(exc),
                "hint": None,
                "details": {"path": str(path)},
            })
        print(json.dumps({"ok": True, "format": fmt, "output": str(path)}, ensure_ascii=False))
        return 0

    sys.stdout.write(content if content.endswith("\n") else content + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
