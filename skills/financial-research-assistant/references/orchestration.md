# Orchestration

The assistant follows a lightweight deterministic pipeline:

```
Planner -> Executor -> Validator -> Report Builder
```

The Executor records each quantitative result in the Evidence Registry as it
runs; the Validator checks the result and its findings against that registry
before the Report Builder renders output.

There is no agent framework, database, web server, GUI, external API or LLM
client. The Python package can be imported and used directly; the host LLM is
only responsible for interpreting natural language requests into a plan and
explaining validated results.

## Planner (`planner.py`)

`ResearchPlanner.compile(plan, base_dir=None)` and `validate(...)` perform:

1. JSON compatibility checks (reject NaN/Infinity, non-string keys and
   non-JSON types) before touching any Skill.
2. Task type lookup against the deterministic `TASK_DEFINITIONS` catalog.
   Fields allowed for the task are enforced; unsupported fields, task types
   and analysis modules produce structured plan errors.
3. Output settings (`format` in `json|markdown`, `language` in `en`), options
   (`use_adjusted_close`, `annualization_periods`), period, comparison
   currency (`USD|HKD|CNY`), risk-free rate (finite number; top-level and
   `market_data.risk_free_rate` must not conflict) and licensing validation.
4. Local path resolution and confinement to `base_dir` (default current
   working directory; CLI uses the plan file's directory), extension checks
   and existence checks. Missing files become `missing_inputs`; security and
   format violations become plan errors.
5. Company identifier validation and normalization through Stock Comparison's
   ticker normalizer, duplicate detection and company scope checks (exactly
   one for `company_analysis`, at least two for comparison/historical/
   comprehensive tasks).
6. Calculator validation: registered calculation name, allowed parameters,
   required parameters (missing -> `missing_inputs` such as
   `inputs.equity_value`), finite scalar parameters and `rate_unit`.
7. Analysis flag resolution: explicit `analysis` uses only provided true
   flags; omitted `analysis` uses task defaults, with data-aware defaults for
   comparison/comprehensive tasks (fundamentals when reports exist, valuation
   when reports and snapshots exist, historical/risk when prices cover every
   company).
8. Missing critical input detection per module and deterministic step
   compilation. Steps list the capability, dependencies and per-module missing
   inputs.

The planner never executes calculations and never allows a plan to name a
callable, module path, expression or shell command.

## Capability Registry (`registry.py`)

Five capabilities are registered:

| Capability | Skill | Used by |
| --- | --- | --- |
| `calculate_financial_metric` | financial-calculator | `financial_calculation` |
| `analyze_financial_statements` | financial-statement-analyzer | `company_analysis` |
| `compare_companies` | stock-comparison | `company_comparison`, `comprehensive_research` |
| `analyze_historical_performance` | stock-comparison | `historical_performance`, `company_comparison`, `comprehensive_research` |
| `generate_research_report` | financial-research-assistant | report generation for all tasks |

Each capability metadata record describes its name, description, associated
Skill, required and optional inputs, outputs, dependencies, validation
requirements and task types. `get_capabilities()` returns JSON metadata for
downstream consumers; `list_capabilities()` and `get_capability(name)` return
copies. `register_capability(spec, handler)` and `register_handler(name,
handler)` allow explicit extension without changing the core architecture.
Handlers for the four execution capabilities are registered explicitly at
import time in `executor.py`; `generate_research_report` is exposed through
`generate_report()` in the public API.

## Executor (`executor.py`)

`ResearchExecutor.execute(compiled)` validates the compiled plan, runs steps
in deterministic order, checks declared step dependencies, and merges step
outcomes into the shared `ExecutionContext`.

Task mapping:

- `financial_calculation` -> `calculate_financial_metric`.
- `company_analysis` -> `analyze_financial_statements`.
- `company_comparison` / `comprehensive_research` -> `compare_companies` for
  fundamental/valuation flags plus `analyze_historical_performance` for
  historical/risk flags. The two Stock Comparison calls are independent: the
  fundamentals call receives only financial reports (and snapshots when
  valuation is requested), while the performance call receives only prices,
  benchmarks, snapshots/licensing as needed. This avoids duplicate Financial
  Statement Analyzer runs and lets one module fail or be skipped while the
  other completes.
- `historical_performance` -> `analyze_historical_performance` only.

Execution behavior:

- A module whose `missing_inputs` list is non-empty is not executed; it is
  recorded as skipped with the missing fields as its reason.
- If every module in a step is missing inputs, the step returns `needs_input`
  without calling the Skill.
- Upstream errors from adapters are converted to structured error records and
  mark the affected modules failed; if other modules completed the top-level
  status becomes `partial`, otherwise `failed`.
- Upstream warnings, limitations, missing data, validation summaries,
  assumptions, data sources, company summaries and licensing records are
  preserved and merged with deduplication.
- Relative financial advantages and financial-risk observations are generated
  deterministically only when a metric passes a conservative level threshold;
  negative profitability or negative interest coverage remains a neutral
  `comparison` finding. They never override evidence status and are capped to a
  small number of observations.
- Data-source records are merged deterministically: `provided`/`ok` records
  are never downgraded to `not_requested`, metadata and licensing are
  preserved, and genuine same-field conflicts are both logged and surfaced as
  warnings.
- Modules that were not requested do not emit requested-but-missing warnings;
  their data-source status is `not_requested`, distinct from requested
  `unavailable` or `invalid_input` records.
- Top-level status aggregation: all requested ready modules completed ->
  `completed`; some completed and some skipped/failed -> `partial`; nothing
  completed and inputs missing -> `needs_input`; failures with no usable
  module -> `failed`.

## Adapters (`adapters/`)

- `CalculatorAdapter` locates the sibling `financial_calculator` package,
  exposes calculation listing/description for planner validation and calls
  `Calculator.calculate` without altering inputs, outputs or conventions.
- `StatementAdapter` wraps Stock Comparison's public `FinancialAdapter`, which
  invokes `FinancialStatementAnalyzer.analyze` for files, normalized payloads
  or completed analyzer results. It preserves incomplete field flags and
  provides statement provenance lookup helpers for evidence sources.
- `ComparisonAdapter` locates `stock_comparison` and calls
  `StockComparator.compare`, plus ticker normalization and metric descriptions.
  No data loader, ratio, valuation, performance or risk logic is duplicated.

Adapters add sibling Skill script directories to `sys.path` only if the
packages are not already importable, so the package works offline and can be
imported with only its own `scripts/` directory on the path.

## Validator (`validator.py`)

`verify_result(result)` performs centralized deterministic validation:

- Strict JSON safety (finite numbers, string keys, supported types).
- Evidence ID format and uniqueness (`EV###`), required fields, status
  vocabulary, value presence for computed records, presence of reasons for
  non-computed records, period and currency requirements for financial and
  valuation evidence.
- Finding ID format and uniqueness (`F###`), type/status vocabulary,
  hypothesis label consistency, existence of every referenced evidence ID,
  structured reference value matching (numeric tolerance 1e-9), company,
  metric and period consistency, and requirement that supported findings
  reference only computed evidence.
- Comparative findings must cover all named companies with one consistent
  metric; pairwise findings must match evidence pair metadata.
- Non-computed evidence requires warnings or limitations disclosure at the
  result level.

`assert_json_safe` is also called before results are returned and before JSON
output. Report builders call `verify_result` and raise
`ReportVerificationError` when verification fails.

## Report Builder (`report_builder.py`)

The Markdown builder renders only sections supported by data, uses evidence
records and finding statements directly (no free-text numeric parsing),
numbers sections sequentially, and labels relative observations clearly. The
JSON builder verifies and serializes the full result with `allow_nan=False`.

## CLI (`scripts/research.py`)

The CLI loads a plan JSON file, sets `base_dir` to the plan file's directory,
executes the plan and prints JSON or Markdown. Exit codes: 0 completed,
3 partial, 2 needs_input, 1 failed or malformed configuration. With
`--output`, content is written and a compact JSON status summary is printed.
