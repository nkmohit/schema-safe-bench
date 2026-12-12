# Testing saved SQL predictions

Use `check` when changing a prompt, retriever, model or SQL generator. It runs two
sets of saved predictions and one trusted reference per question against the same
static SQLite database. The check makes no generation requests. After validation,
SQLite executes the original SQL text. The historical BIRD runner executes a
rendered form of the parsed SQL. Both paths require the read-only checks.
A valid SQLite extension that the parser cannot resolve can still be rejected.

Use [named snapshots](snapshots.md) to check the same predictions against several
databases in one command. Single-database suites keep the version 1 format.
A version 2 suite retains completed results and exits 2 if any snapshot is incomplete.

To work from a test database and a task CSV, [build a suite](build-a-suite.md)
and [capture your application's predictions](prediction-capture.md). Follow the
steps below to hand-write YAML or customize an existing suite.

## Build a first suite

Start with [uv](https://docs.astral.sh/uv/) in an empty directory. If you followed
[the README](../README.md#reproduce-the-failure) and already have `shop/suite.yaml`,
reuse that directory and skip the `init` line. Keep `$wheel` set in the same Bash session.

```bash
wheel=https://github.com/nkmohit/schema-safe-bench/releases/download/v0.5.0/schema_safe_bench-0.5.0-py3-none-any.whl
uvx --python 3.12 --from "$wheel" schema-safe-bench init --example shop
```

Use `uv run --locked` in place of `uvx --python 3.12 --from "$wheel"` when
[running from source](../README.md#run-from-source). If the wheel is installed
in an active Python 3.12 environment, run `schema-safe-bench` directly.

The `shop/` directory contains `shop.sqlite`, a five-task `suite.yaml`, `baseline.json` and
`candidate.json`. To try a smaller test, save these three **new files** alongside
the example database.

**revenue.yaml**

```yaml
format_version: "1"
suite_id: revenue
database: shop.sqlite
tasks:
  - task_id: paid
    question: How much revenue came from paid orders?
    reference_sql: SELECT SUM(amount) FROM orders WHERE status = 'paid'
    policy: bag
  - task_id: names
    question: List the customer name on every order, including repeated orders.
    reference_sql: SELECT customer FROM orders
    policy: bag
```

**before.json**

```json
{
  "paid": "SELECT SUM(amount) FROM orders WHERE status = 'paid'",
  "names": "SELECT customer FROM orders"
}
```

**after.json**

```json
{
  "paid": "SELECT SUM(amount) FROM orders",
  "names": "SELECT DISTINCT customer FROM orders"
}
```

```bash
uvx --python 3.12 --from "$wheel" schema-safe-bench check \
  --suite shop/revenue.yaml \
  --baseline shop/before.json \
  --candidate shop/after.json \
  --json revenue.json \
  --html revenue.html
```

The command writes both reports and exits 1. The new revenue query includes a
refunded order. The new customer query collapses two orders by the same customer.
Both answers regressed. Change only the `names` policy to `set` and rerun with new
report paths. Now only `paid` fails, while the bag diagnostic still flags `names`.
Pick a policy according to the question before comparing real systems.

## Specify the comparison

| Task policy | What must match | Good fit |
|---|---|---|
| `bag` (default) | Column count and rows including repeated occurrences, in any order | One row per purchase |
| `ordered` | Column count, repeated occurrences and row sequence | Top customers with an explicit tie-breaker |
| `set` | Distinct row tuples in any order, as in BIRD | Unique cities served |

Values compare by position. Column aliases do not matter. Two empty sets match
under `set` even when the column counts differ. For `ordered`, include a deterministic
`ORDER BY` in your reference and predictions. Results that disagree with the bag
diagnostic still score according to the declared task policy.

- Use a UTF-8 YAML file with a quoted version `"1"`, a suite ID, one database and
  at least one task. Give each task a unique ID, nonempty question and trusted
  reference SQL. Use 1–128 ASCII letters, digits, periods, underscores or hyphens
  for IDs. Quote IDs that YAML might parse as numbers or booleans.
- Place a static test database in the suite directory or a subdirectory. Specify
  its relative path in `database`. A nonempty SQLite write-ahead log or a change
  to the snapshot during the check invalidates the comparison.
- Supply exactly one nonempty string per task ID in each JSON object. Use one
  read-only SQLite query or the literal `ABSTAIN`. Keep the trusted references
  out of the generation prompt. Preserve the same questions for both prediction files.
- The optional top-level `execution` mapping defaults to `row_limit: 1000`,
  `vm_step_budget: 1000000` and `progress_interval: 1000`. Both prediction sets
  and the reference use these controls. See the [SQL policy](safety-policy.md).
- Include counterexamples in the fixture. A database where every order is paid
  cannot expose the missing status filter in this example.

## Use in CI

Add this step to your own GitHub Actions job after checking out your project,
installing `uv` and preparing test inputs under `fixtures/`. Put the static SQLite
database beside `suite.yaml` or in a subdirectory and point `database` at it.
The release runs in an isolated environment, so your project needs no Python
lockfile or SchemaSafeBench checkout.

```yaml
- name: Check SQL regressions
  shell: bash
  env:
    WHEEL: https://github.com/nkmohit/schema-safe-bench/releases/download/v0.5.0/schema_safe_bench-0.5.0-py3-none-any.whl
  run: |
    uvx --python 3.12 --from "$WHEEL" schema-safe-bench check \
      --suite fixtures/suite.yaml \
      --baseline fixtures/baseline.json \
      --candidate fixtures/candidate.json \
      --fail-on regression \
      --json results/local/check.json \
      --html results/local/check.html
```

| Exit | Meaning | Action |
|---|---|---|
| 0 | No task lost a match, or `--fail-on never` was used | Review unchanged failures separately |
| 1 | A baseline match was lost under the default regression policy | Inspect the listed IDs and expected answers |
| 2 | A usage, input or reporting problem prevents a reliable check | Fix the inputs, execution limits or output paths and retry |

A regression is any transition from `match` to `different`, `invalid`, `abstained`
or `execution_error`. An improvement elsewhere cannot cancel it. Two failing
answers may have different failure modes without triggering the regression gate.
An invalid or incomplete reference, interrupted prediction or truncated result
stops the affected comparison. A group continues with the remaining snapshots.
`--fail-on never` still surfaces these input and execution problems.
The standalone `demo` exits 0 when it successfully demonstrates its intentional failure.

The report options are independent. Use fresh paths for each run. The reports
include IDs, counts and a fingerprint of the normalized suite and database.
They omit SQL, question text and row values. Treat the IDs and fingerprint as
potentially identifying before sharing. The research runner uses different outputs
and can store raw responses and result rows.

### Publish a job summary

With SchemaSafeBench 0.4.0 or a source checkout supporting `--summary`, use
`check --summary review.md` for a compact Markdown report. The match counts
show how many tasks the baseline actually protects. Non-matches include
abstentions, invalid queries, execution errors and different results. A zero-match
baseline triggers a warning in both the terminal and summary. The warning leaves
the gate unchanged.

Each list shows the first 20 affected task IDs and the total count. Use `--json`
to retain all outcomes. The summary also records the installed checker version,
SQLite runtime version and suite SHA-256. The fingerprint identifies the suite and
database, so keep the two prediction files separately for reproduction.

This alternative GitHub Actions step assumes `schema-safe-bench` is installed on
the runner and your three inputs are under `fixtures/`. The runner provides an
existing job summary file. Write to a **new** file first, then append the result.
Saving the exit status lets reviewers see the evidence even when the gate fails.

```yaml
- name: Check SQL and publish the job summary
  shell: bash
  run: |
    report="$(mktemp -d)/review.md"
    status=0
    schema-safe-bench check \
      --suite fixtures/suite.yaml \
      --baseline fixtures/baseline.json \
      --candidate fixtures/candidate.json \
      --summary "$report" || status=$?
    if [[ ! -s "$report" ]]; then
      echo '**SQL check incomplete.** No fresh summary was produced.' >> "$GITHUB_STEP_SUMMARY"
      exit 2
    fi
    cat "$report" >> "$GITHUB_STEP_SUMMARY"
    exit "$status"
```

## Python API

After creating the two-task files above, save this as `check_revenue.py` beside
the `shop/` directory. The function returns a JSON-ready dictionary. Your
application decides whether to fail the build.

```python
from pathlib import Path

from schema_safe_bench.check import check_suite

root = Path("shop")
report = check_suite(root / "revenue.yaml", root / "before.json", root / "after.json")
for case in report["cases"]:
    if case["change"] == "regression":
        print(case["task_id"], case["baseline"], "->", case["candidate"])

if report["regressions"]:
    raise SystemExit(1)
```

Run it in an isolated Python environment with the same release. The original
two-task example prints `paid` and `names` regressions and exits 1.

```bash
uv run --python 3.12 --with "$wheel" python check_revenue.py
```

From the source checkout, use `uv run --locked python check_revenue.py` instead.
Allow input and database errors to fail your job. Treat a missing report as an
incomplete check. When debugging a mismatch, inspect the corresponding SQL locally
and confirm the fixture actually distinguishes the two interpretations.
