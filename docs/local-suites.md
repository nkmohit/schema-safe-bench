# Testing saved SQL predictions

Use `check` when changing a prompt, retriever, model or SQL generator. It runs two
sets of saved predictions and one trusted reference per question against the same
static SQLite database. The check makes no generation requests. After validation,
SQLite executes the original SQL text. The historical BIRD runner executes a
rendered form of the parsed SQL. Both paths require the read-only checks.
A valid SQLite extension that the parser cannot resolve can still be rejected.

The commands below assume [the checkout is installed](../README.md#try-it). Run
them from its root. If you already installed the wheel in an active Python 3.12
environment, run `schema-safe-bench` directly without the `uv run --locked` prefix.

## Build a first suite

Generate the shop fixture in a fresh directory. If you already ran the README
example, use that directory and skip this command.

```bash
uv run --locked schema-safe-bench init --example shop --output results/local/shop
```

The directory contains `shop.sqlite`, a five-task `suite.yaml`, `baseline.json` and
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
uv run --locked schema-safe-bench check \
  --suite results/local/shop/revenue.yaml \
  --baseline results/local/shop/before.json \
  --candidate results/local/shop/after.json \
  --json results/local/revenue.json \
  --html results/local/revenue.html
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

After your job installs the package and prepares a controlled fixture and two
prediction files, run the checker as a normal step. This GitHub Actions example
assumes a checkout with `uv` installed and test inputs under `fixtures/`.

```yaml
- name: Check SQL regressions
  run: |
    uv run --locked schema-safe-bench check \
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
stops the check. `--fail-on never` still surfaces these input and execution problems.
The standalone `demo` exits 0 when it successfully demonstrates its intentional failure.

The report options are independent. Use fresh paths for each run. Both formats
include IDs, verdicts, counts and a fingerprint of the normalized suite and database.
Neither includes SQL, question text or row values. Treat the IDs and fingerprint as
potentially identifying before sharing. The research runner has different outputs
and can store raw responses and result rows.

## Python API

Run this example after creating the two-task files above. The function returns a
JSON-ready dictionary. Your application decides whether to fail the build.

```python
from pathlib import Path

from schema_safe_bench.check import check_suite

root = Path("results/local/shop")
report = check_suite(root / "revenue.yaml", root / "before.json", root / "after.json")
for case in report["cases"]:
    if case["change"] == "regression":
        print(case["task_id"], case["baseline"], "->", case["candidate"])

if report["regressions"]:
    raise SystemExit(1)
```

Allow input and database errors to fail your job. Treat a missing report as an
incomplete check. When debugging a mismatch, inspect the corresponding SQL locally
and confirm the fixture actually distinguishes the two interpretations.
