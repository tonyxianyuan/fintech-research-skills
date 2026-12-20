# Local Test Fixtures

Real third-party annual reports are kept local and are not redistributed with
this repository. PDFs in this directory are git-ignored.

For optional real-report integration tests, place your own copies at
`tests/fixtures/<company>/annual_report.pdf` using the paths and SHA-256
checksums documented in `tests/integration/README.md`, then run:

```bash
python -m pytest tests/integration --run-real-reports
```

Public tests use synthetic JSON/CSV/XLSX data created in test helpers and do
not require any real report or third-party dataset.
