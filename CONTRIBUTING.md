# Contributing to FinTech Research Skills

Thanks for your interest in improving the project. This repository contains
deterministic Python financial analysis Skills and their documentation.
Contributions should preserve technical accuracy, reproducibility and
responsible data handling.

## Development setup

Requirements: Python 3.10 or newer and Git.

```bash
git clone https://github.com/tonyxianyuan/fintech-research-skills.git
cd fintech-research-skills
python -m venv .venv
```

Activate the virtual environment:

```powershell
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
```

```bash
# Linux / macOS
source .venv/bin/activate
```

Install dependencies and run the test suite from the repository root:

```bash
python -m pip install -r requirements.txt
python -m pytest
```

`pytest.ini` adds the four `skills/*/scripts/` directories to `pythonpath`, so
tests and examples import the Skill packages without installing them.

Useful test subsets:

```bash
python -m pytest tests/test_tvm.py tests/test_ratios.py   # Financial Calculator
python -m pytest tests/fsa                                # Financial Statement Analyzer
python -m pytest tests/sc                                 # Stock Comparison
python -m pytest tests/fra                                # Financial Research Assistant
```

Optional real-report integration tests under `tests/integration/` are skipped
by default because they require locally supplied third-party annual reports
and golden files. See `tests/integration/README.md` before enabling them.

## Reporting bugs

Open an issue with:

- a minimal, sanitized reproduction using synthetic data where possible;
- the exact command or Python call, the expected result and the actual result;
- the Python version and the output of `python -m pytest` if relevant;
- whether the problem is in a calculation, normalization, parser, validation
  rule, CLI contract or documentation.

Do not attach confidential data, personal information, API credentials or
third-party reports you are not allowed to redistribute. Describe the data
shape instead.

## Proposing improvements

- For a bug fix or focused documentation correction, open a pull request with
  tests where behavior changes.
- For a new calculation, data format, accounting standard, metric or Skill
  capability, open an issue first describing the scope, inputs, formulas or
  conventions, expected outputs and limitations.
- Keep changes modular. A new feature should belong to the appropriate Skill
  package and reuse existing public APIs instead of duplicating logic.
- Do not add network access, automatic market-data retrieval, LLM calls inside
  the Python packages, or new runtime dependencies without prior discussion.

## Coding conventions

- Target Python 3.10+ syntax; use `from __future__ import annotations` and type
  hints where the surrounding module uses them.
- Runtime packages must use the Python standard library. The only permitted
  third-party runtime dependency is `pypdf` for PDF text extraction; `pytest`
  is a test-only dependency.
- Do not import network, scraping or LLM client libraries in Skill runtime
  code.
- Return JSON-compatible values only (no `NaN` or `Infinity`). Raise structured
  Skill errors with a stable code and a useful message; CLI entry points must
  return structured JSON errors and documented exit codes.
- Input handling must be explicit: validate types and ranges, reject unknown
  fields where a contract is closed, and never invent missing values.
- Keep documentation and examples ASCII-only English, consistent with the
  existing repository convention enforced by the test suite.
- Preserve existing public APIs when possible. If an API change is required,
  document it and update affected tests, examples and Skill references.

## Documentation conventions

- Update the relevant `SKILL.md`, `references/` file and, when appropriate,
  `README.md` or `docs/architecture_overview.md` in the same change.
- Every command in documentation must be executable from the repository root
  as written. Show verified outputs or describe the output structure without
  inventing numbers.
- Use relative links for repository files and Mermaid diagrams where they
  clarify architecture or flow.
- State limitations, assumptions and data licensing constraints plainly.
  Avoid marketing language, performance claims and guarantees of financial
  accuracy.

## Financial correctness requirements

- Every formula or method must have a documented definition, units, timing
  convention and sign convention (for example: decimal rates versus explicitly
  requested percentage conversion; expenses as positive magnitudes; cash flow
  timing).
- Calculations must be deterministic and free of hidden defaults. When an
  input is missing or not comparable, return an explicit skipped, incomplete,
  not-comparable or error status with a reason.
- New financial behavior needs tests against independent reference values,
  identities or boundaries where applicable, not only tests that mirror the
  implementation.
- Accounting-standard differences, currency differences, fiscal period
  mismatches and unit scaling must be flagged, not silently normalized across
  standards or converted without explicit FX data.
- Do not present deterministic observations as forecasts, ratings or
  investment advice.

## Adding a new calculation

A new Financial Calculator calculation requires:

1. A registry entry with category, parameter definitions (types, units,
   required/optional flags, rate parameters), outputs, formula and
   assumptions.
2. An implementation in the appropriate module (`tvm.py`, `corporate.py`,
   `valuation.py`, `bond.py`, `bond_dated.py`, `ratios.py`, `portfolio.py`),
   returning the standard result envelope.
3. Tests covering reference values, boundary and invalid-input cases, the
   percentage-conversion behavior if rates are involved, and CLI behavior.
4. Documentation updates in `skills/financial-calculator/SKILL.md`,
   `references/formulas.md`, `references/conventions.md` or
   `references/ratio-definitions.md`.
5. If another Skill consumes the metric, update its registry, metric catalog,
   report template and tests.

## Adding a new data source

The project is offline-first. Before adding a local file format, dataset
schema or parser:

1. Open an issue describing the format, example structure and the Skill that
   will consume it.
2. Implement parsing and validation in the owning Skill, with explicit error
   handling for malformed or unsupported input.
3. Preserve provenance (file, sheet/page/row, raw label and value, units,
   currency, period) and document the schema in `references/`.
4. Add synthetic fixtures and tests only. Never commit real third-party
   datasets or reports without verified redistribution permission.
5. Review whether `README.md`, `DATA_LICENSE.md` and `examples/` need updates.

External APIs and network data retrieval are out of scope for this repository.

## Do not submit

- API keys, tokens, passwords, credentials or `.env` files.
- Private or personal data, customer data or confidential reports.
- Unlicensed market datasets, scraped price histories or third-party data
  dumps.
- Copyrighted annual reports, filings, figures or excerpts without permission.
- Real-company golden expectations derived from reports you cannot
  redistribute.
- Agent memory files, chat logs, local absolute paths or generated cache and
  output directories.
- Generated reports that contain restricted third-party content.

## Regression tests

Add or update regression tests whenever you change:

- a financial calculation, formula, unit or sign handling;
- parser extraction, field mapping, normalization, currency or period logic;
- validation tolerances or accounting-identity rules;
- ticker, FX or period alignment in Stock Comparison;
- plan validation, evidence linking or report verification in the Financial
  Research Assistant.

Run the full suite before opening a pull request and report the result.

## Pull request checklist

- [ ] Full test suite passes locally (`python -m pytest`).
- [ ] New or changed behavior is covered by tests using synthetic data.
- [ ] Documentation and Skill references are updated and ASCII-only.
- [ ] No credentials, private data or restricted third-party datasets are
      included.
- [ ] No new runtime dependency was added without prior discussion.
