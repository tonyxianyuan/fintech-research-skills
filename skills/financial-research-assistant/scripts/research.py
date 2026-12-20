#!/usr/bin/env python3
"""Command-line entry point for the Financial Research Assistant Skill.

Examples:
    python skills/financial-research-assistant/scripts/research.py --config plan.json
    python skills/financial-research-assistant/scripts/research.py --config plan.json --format markdown --output report.md

Relative file paths inside the research plan are resolved against the
configuration file's directory and must remain inside that directory tree.
No network requests are made and no LLM is invoked.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

_SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from financial_research_assistant import (  # noqa: E402
    FinancialResearchAssistant,
    REPORT_FORMATS,
    ResearchAssistantError,
    build_json,
    build_markdown,
)

_EXIT_CODES = {
    "completed": 0,
    "partial": 3,
    "needs_input": 2,
    "failed": 1,
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="research.py",
        description=(
            "Run an offline, evidence-backed financial research plan through the "
            "Financial Calculator, Financial Statement Analyzer and Stock Comparison Skills."
        ),
    )
    parser.add_argument("--config", required=True, help="Path to a research plan JSON file.")
    parser.add_argument(
        "--format",
        choices=tuple(REPORT_FORMATS),
        default=None,
        help="Output format (default: plan output.format or json).",
    )
    parser.add_argument("--output", help="Optional output file path. When omitted, output is printed to stdout.")
    return parser


def load_plan(path: str | pathlib.Path) -> dict:
    config_path = pathlib.Path(path)
    if not config_path.is_file():
        raise ResearchAssistantError(
            f"Research plan file not found: {config_path}",
            code="config_not_found",
        )
    try:
        payload = json.loads(config_path.read_text(encoding="utf-8-sig"))
    except (json.JSONDecodeError, UnicodeDecodeError, OSError) as exc:
        raise ResearchAssistantError(
            f"Could not read research plan '{config_path.name}': {exc}",
            code="invalid_config",
        ) from exc
    if not isinstance(payload, dict):
        raise ResearchAssistantError(
            "Research plan file must contain a JSON object.",
            code="invalid_config",
        )
    return payload


def _fail(error: dict, code: int = 1) -> int:
    print(json.dumps({"ok": False, "error": error}, ensure_ascii=False, indent=2))
    return code


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    config_path = pathlib.Path(args.config)
    base_dir = config_path.resolve().parent
    try:
        plan = load_plan(config_path)
        output_cfg = plan.get("output") if isinstance(plan.get("output"), dict) else {}
        fmt = args.format or (output_cfg.get("format") if isinstance(output_cfg.get("format"), str) else "json")
        if fmt not in REPORT_FORMATS:
            fmt = "json"
        assistant = FinancialResearchAssistant()
        result = assistant.execute(plan, base_dir=base_dir)
        content = build_json(result) if fmt == "json" else build_markdown(result)
    except ResearchAssistantError as exc:
        return _fail(exc.to_dict())
    except Exception as exc:  # pragma: no cover - defensive structured boundary
        return _fail({
            "type": type(exc).__name__,
            "code": "unexpected_error",
            "message": str(exc),
            "hint": None,
            "details": {},
        })

    exit_code = _EXIT_CODES.get(result.get("status"), 1)
    output_path = args.output
    if output_path:
        path = pathlib.Path(output_path)
        if not path.is_absolute():
            path = pathlib.Path.cwd() / path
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
        print(json.dumps({
            "ok": result.get("status") in ("completed", "partial"),
            "status": result.get("status"),
            "format": fmt,
            "output": str(path),
            "missing_inputs": result.get("missing_inputs") or [],
        }, ensure_ascii=False))
        return exit_code

    sys.stdout.write(content if content.endswith("\n") else content + "\n")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
