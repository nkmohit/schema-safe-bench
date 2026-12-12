# Changelog

## 0.5.0 · 2026-12-12

- [Build a suite](docs/build-a-suite.md) from a reviewed task CSV and a static
  SQLite test database. The builder checks that each reference reproduces
  and its counterexample returns a different result under the chosen policy.
  It copies the entire fixture to a new directory. Existing suites need no changes.
- Create the CSV in an offline [task worksheet](tools/task-worksheet.html) or
  use `suite template`. Browser tests now exercise the worksheet and Studio in CI.
- [Capture predictions](docs/prediction-capture.md) from a Python application
  using the question-only export. Both new workflows require a local filesystem
  with hard links. The CLI and checker have no new runtime dependencies.
- Include the Python typing marker in both release distributions so type
  checkers can discover the package annotations.
- The [SQL Regression Check skill](docs/agent-skill.md) now covers setup and
  distinguishes verifying a fixture from scoring application predictions.

## 0.4.0 · 2026-12-12

- Check saved predictions against [named SQLite snapshots](docs/snapshots.md)
  in one command. Start with `init --example retail`. Version 1 suites keep
  their report format. Version 2 groups retain completed results and return
  exit 2 if any snapshot is incomplete.
- Open grouped reports in [Studio](docs/studio.md) and compare outcomes offline.
  Use a single-database suite for live editing.
- Add `check --summary` for [Markdown job summaries](docs/local-suites.md#publish-a-job-summary)
  and warn when the baseline has no matches to protect. The regression gate
  remains unchanged. The [agent skill](docs/agent-skill.md) now reads both formats.
- Handle a malformed CTE body as invalid SQL in local checks. Previously a
  bare identifier in place of a query could stop the check without a report.

## 0.3.0 · 2026-12-12

- Edit candidate SQL and rerun a controlled suite in [Studio](docs/studio.md).
  Open saved JSON comparisons in the downloadable offline preview.
- Use the [SQL Regression Check skill](docs/agent-skill.md) from a coding agent
  with local shell access. The portable ZIP contains instructions, interface
  metadata and the license.
- Resolve qualified SQLite aliases in separate SELECT scopes for local checks.
  Older versions could miss a lost match when a baseline reused an alias.
- Report malformed nested inputs and oversized JSON numbers as incomplete checks
  with exit 2. The historical research validation path stays unchanged.

## 0.2.1 · 2026-12-12

- Keep valid SQLite baselines eligible for regression checks when they use
  named CTE columns, wildcard projections, trailing comments, views or generated
  columns. These cases could hide a lost match in 0.2.0.
- Remove SQL context from unsupported-syntax warnings in local checks. If you
  used 0.2.0 in CI, check access to earlier logs before sharing them.
  Excessive SQL nesting now returns exit 2 with the task ID.
- Identify interrupted queries by the SQLite result code. An ordinary query
  error containing the word "interrupted" no longer stops the whole comparison.
- Request interruption at the configured SQLite step budget. Earlier releases
  allowed an extra callback interval. Near-limit queries may now return an
  incomplete result. See [execution limits](docs/safety-policy.md) before
  comparing runs from different versions.
- Use `schema-safe-bench --version` to identify the installed release.
- Run the [quick start and CI examples](docs/local-suites.md) directly from a
  published wheel. Download the self-contained shop report from the release.
- Replay the B3 and B5 predictions for [question 414](docs/smoke-audit.md)
  with set and duplicate-sensitive comparison. Historical results are unchanged.

## 0.2.0 · 2026-12-12

### Local SQL regression checks

- Run `schema-safe-bench demo` to see a revenue regression despite two identical scores.
  Use `init --example shop` to get an editable synthetic database and prediction files.
- Compare saved predictions with `check` or `schema_safe_bench.check.check_suite`.
  A lost match fails CI even when a different task improves. Unusable inputs exit 2.
  Choose duplicate-sensitive, ordered or set equality per task.
- Write an offline interactive HTML comparison or JSON report. Both retain IDs and
  a suite fingerprint. Neither contains SQL, questions or database rows.
- Explore how a second retail fixture reveals a join that double-counts shipping.
  See [the example](examples/retail/README.md) and [suite guide](docs/local-suites.md).

### Research and compatibility

- Mark incomplete comparisons unavailable and reject stale evidence hashes,
  incompatible task pairs and truncated verification results. The historical smoke
  files remain unchanged. Recomputed reports for B3 and B5 flag task 637.
- Resolve implicit SQLite foreign keys, preserve canonical column names, handle
  tokenization errors and verify B4 outputs before repair or abstention. Corrected
  join hints may invalidate a recorded prompt digest. Local suites run original
  validated SQLite text. The BIRD study retains SQL rendering for compatibility.
- Use the [offline audit](docs/smoke-audit.md) to reproduce the historical lexical
  contexts and review validator changes. See [migration notes](docs/evaluation-v2.md).
- Require Pydantic 2.12+ and Typer 0.26.8+ on Python 3.12. Check wheel installation
  outside a checkout. Restrict source distributions to code and package metadata.

## 0.1.0 · Research baseline

Initial BIRD Mini-Dev research implementation, eight 20-question smoke runs,
paired comparisons and a full-study readiness report. The 500-task evaluation remains
incomplete. No full-study score is claimed.
