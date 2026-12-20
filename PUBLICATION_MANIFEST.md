# Publication Manifest

This manifest classifies the working tree for a future public GitHub release.
It is a review aid only. No `git add`, commit, tag or push is performed by the
release-remediation work.

## Publish (original code, docs, templates and synthetic examples)

- `.gitignore`, `LICENSE`, `DATA_LICENSE.md`, `PUBLICATION_MANIFEST.md`
- `README.md`, `README-ch-CN.md`, `requirements.txt`, `pytest.ini`
- `docs/` (`docs/architecture_overview.md`)
- `skills/financial-calculator/` (all source and references)
- `skills/financial-statement-analyzer/` (all source, references and assets)
- `skills/stock-comparison/` (all source, references and assets)
- `skills/financial-research-assistant/` (all source, references and assets)
- `examples/` including synthetic datasets under `examples/stock-comparison/`
  and `examples/financial-research-assistant/data/`
- `tests/` public synthetic tests: `tests/conftest.py`, `tests/test_*.py`,
  `tests/fsa/` (minus local PDFs), `tests/sc/`, `tests/fra/`
- `tests/integration/` test source and `tests/integration/README.md`
  (tests are skipped unless local real reports are supplied)
- `tests/fixtures/README.md`

## Keep local (do not publish without verified redistribution permission)

- `tests/fixtures/**/annual_report.pdf` - four real third-party annual reports
- `tests/golden/*.json` - extracted expectations derived from those reports

These paths are excluded by `.gitignore`. Local copies may remain for optional
checks with `python -m pytest tests/integration --run-real-reports`.

## Ignore (never publish or commit)

- `.workbuddy/` and any agent memory, logs or conversation exports
- `.pytest_cache/`, `__pycache__/`, `*.pyc`, virtual environments
- credentials, tokens, `.env*`, private keys or personal data
- local `/data/`, temporary reports, audit output and scratch files

## Requires licensing review before publishing

- Any newly added real financial report, filing, market dataset or extracted
  golden table
- Any copied third-party text, table, figure, logo or screenshot not covered by
  the project MIT License
- Any contribution carrying its own copyright or license notice

## Pre-release checklist

1. Run public synthetic tests without local PDFs or golden files.
2. Run optional local integration tests only when authorized fixtures exist.
3. Confirm `git status --ignored` shows no report/data/cache/agent files staged.
4. Review third-party dependencies and notices (`pypdf` is installed separately).
5. Confirm `LICENSE` and `DATA_LICENSE.md` match the intended release scope.
6. Confirm `README.md`, `README-ch-CN.md` and `docs/architecture_overview.md`
   describe the current code and use verified commands.
