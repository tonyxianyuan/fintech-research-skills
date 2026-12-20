# Optional Local Real-Report Integration Tests

The public test suite uses synthetic datasets only. Real third-party annual
reports and golden extracted datasets are **not** redistributed with this
repository because their redistribution terms have not been verified.

These optional tests validate the Financial Statement Analyzer and Financial
Research Assistant against four local annual reports. They are skipped by
default and require an explicit flag.

## Required local files

Place the exact editions below under `tests/fixtures/` and the manually
verified extraction expectations under `tests/golden/`. The fixture directory
is git-ignored for PDFs and the golden directory is fully git-ignored.

| Company | Ticker for tests | Local path | SHA-256 |
| --- | --- | --- | --- |
| Guardant Health | `GH` | `tests/fixtures/guardant/annual_report.pdf` | `5278e49c46735e0d41c5a5bd11156f6c6d2248d5072ad1fd008406e336dc430d` |
| Tempus AI | `TEM` | `tests/fixtures/tempus/annual_report.pdf` | `f4bf65b3b9dd53a304a9bf89eb333f739db9717af808b995a255aa375b2a2c30` |
| Tencent Holdings | `0700.HK` | `tests/fixtures/tencent/annual_report.pdf` | `2a7547168077c3d9994af673125e77612e8656bc0f17ad189371d7e4088f4e98` |
| Xiaomi Corporation | `1810.HK` | `tests/fixtures/xiaomi/annual_report.pdf` | `b787f0290513e48a95078ed2a68dc1e240da68d204e5dd9aedc59b66a7c75ec2` |

Expected golden files: `tests/golden/guardant.json`, `tempus.json`,
`tencent.json`, `xiaomi.json`. The SHA-256 values are verified before the
optional tests run; a mismatched file fails with an explicit checksum error.

## Obtaining reports

Download the annual reports from the issuers' investor-relations sites or
SEC EDGAR / HKEXnews yourself, after confirming that your intended use and
local storage comply with the applicable terms. Do not commit them to a public
repository unless you have confirmed redistribution permission.

Users can also supply their own reports for normal Skill usage; no fixture is
required for production execution. Point `--input` or a research plan
`financial_report` path at your local file.

## Running

```bash
# Public synthetic suite (default): real-report tests are skipped.
python -m pytest

# Optional local integration suite when all fixtures and golden files exist.
python -m pytest tests/integration --run-real-reports
```

The integration suite covers PDF parsing, golden extraction checks, CLI JSON
output and a full Guardant Health / Tempus AI comparison through the Financial
Research Assistant, including checksum verification, one-parse reuse, negative
equity, incomplete debt, provenance and report interpretation checks.
