# Data, Licensing and Publication Boundaries

This document explains which materials in the FinTech Research Skills
repository are covered by the project's MIT License and which are not.

## A. Original project software

Original source code, documentation, tests, synthetic example data and report
templates in this repository are licensed under the MIT License in `LICENSE`
(Copyright (c) 2026 Xiangtong Yuan), to the extent the project author owns
copyright in those materials.

This includes:

- the four Skill packages under `skills/*/scripts/`;
- `SKILL.md`, `references/`, templates and documentation files;
- the synthetic datasets under `examples/` and the synthetic test inputs
  created by the test suite.

Third-party dependencies are not covered by the project license. `pypdf` is a
separate runtime dependency installed from its own distribution and is not
vendored in this repository. It remains under its own license.

## B. Third-party financial data

The MIT License does not grant rights to third-party financial data or
content. This includes, for example:

- company annual reports, annual report PDFs and exhibits;
- SEC filings such as Forms 10-K, and HKEX filings or announcements;
- historical stock prices, market snapshots, index or benchmark series and
  risk-free rate datasets;
- market data provider datasets and exchange-rate datasets;
- third-party charts, images, logos and screenshots.

Public availability of an annual report, filing or market dataset does not by
itself grant permission to redistribute the document or dataset. Converting
reported figures into CSV, XLSX or JSON does not remove copyright, database or
contractual restrictions that may apply to the underlying data. Attribution
alone does not grant redistribution permission.

The public repository does not bundle real annual reports, real market data
or extracted real-company golden datasets. Public tests, examples and
templates use synthetic data only.

Real annual reports and extracted golden expectations used for optional local
integration tests are kept local and excluded by `.gitignore`:

- `tests/fixtures/<company>/annual_report.pdf`
- `tests/golden/*.json`

`tests/integration/README.md` documents the local paths and SHA-256 checksums
of the editions used during development so that users can supply their own
authorized copies. Users who obtain and use such reports are responsible for
confirming that their storage, processing and use comply with applicable terms
and law.

## C. User-provided data

Users are responsible for:

- confirming they have the rights to process, store and share any supplied
  financial statements, market snapshots, price histories, benchmarks and FX
  rates;
- confirming the accuracy, completeness, timing and suitability of supplied
  data for their purpose;
- recording source and licensing metadata accurately; unknown licensing status
  is preserved as unknown and is never treated as permission;
- not uploading confidential, personal or restricted data to environments that
  do not meet their compliance requirements.

All calculation and analysis run locally in Python. The Skills do not fetch,
scrape, verify, upload or redistribute user datasets.

## D. Research outputs

Generated JSON results and Markdown reports contain calculated values,
comparisons, provenance summaries and references to local source documents.
They are derived from the data supplied by the user and may therefore contain
information derived from third-party financial data.

Before publishing, sharing or redistributing a generated report, users should
verify whether:

- the underlying facts, figures or excerpts are subject to third-party rights
  or contractual terms;
- the license of the supplied dataset permits redistribution of derived data;
- applicable law or professional obligations restrict disclosure.

The project grants no rights to third-party content that may be referenced or
summarized in a report. Offline processing reduces external data flows but
does not eliminate copyright, database or licensing risks, and the project
makes no claim that a generated report is free of third-party restrictions.

## Offline data architecture

All calculations run locally in Python. The project makes no network requests
from runtime code, calls no LLM API, and uses no database or GUI. Financial
statements, snapshots, prices, benchmarks, forecasts and FX rates must be
supplied by the user. See `README.md` and each Skill's `SKILL.md` and
`references/` directory for data schemas, conventions and limitations.
