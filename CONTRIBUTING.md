# Contributing to SchemaSafeBench

A good first contribution is a small question where two plausible SQL queries
give different answers. For example, one refunded order exposes a missing
payment-status filter. Start with the [local suite guide](docs/local-suites.md).

## Report a problem

- Search [existing issues](https://github.com/nkmohit/schema-safe-bench/issues)
  before opening a report. Include a minimal synthetic case, expected and observed
  outcomes, command, Python version and project revision.
- If the checker caught a real regression in your own application, use the
  [regression report form](https://github.com/nkmohit/schema-safe-bench/issues/new?template=regression-caught.yml).
  Describe the change, the lost match and how you verified it. Identify synthetic
  exercises as such. [Issue #14](https://github.com/nkmohit/schema-safe-bench/issues/14)
  tracks progress toward the first independent report.
- Report security concerns privately using [SECURITY.md](SECURITY.md).
  Keep credentials, private schemas, proprietary SQL, database files and raw traces
  out of issues, commits and pull requests.

## Develop locally

Use Python 3.12 and [uv](https://docs.astral.sh/uv/). Start from an up-to-date
checkout and use a descriptive branch, such as `fix/ordered-result-comparison`.

```bash
uv sync --locked --dev
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest -q -rs
```

For CLI and packaging changes, also run `bash scripts/test_distribution.sh`. It
builds and tests an installed wheel outside the checkout. Installation can require
network access. The default test suite needs no API key or downloaded benchmark
database. Tests that require local BIRD assets report a skip when absent.

## Submit a change

1. Add a failing test that isolates the behavior. Generate small databases from
   synthetic rows in a temporary directory.
2. Keep changes focused. Test the fix and document new behavior, exit codes and
   expected failures. Use new report paths to preserve prior runs.
3. Preserve historical study artifacts. Explain any changes to scoring, task
   selection, prompt inputs, configuration or replay compatibility. Follow the
   [research integrity checklist](docs/research-integrity.md) for new claims.
4. Open a pull request with the linked issue, reproduction, checks run and any
   skipped tests. Give reviewers enough context to reproduce the change offline.

You may receive a labeled automated review of a specific commit. The coordinator
checks the findings before posting. Reply with a reproduction, a correction or a
link to the fix. Review comments are advisory. See [how review works](docs/maintenance.md#pull-request-review).

Review the [code of conduct](CODE_OF_CONDUCT.md) and [maintainer playbook](docs/maintenance.md).
