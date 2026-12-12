# Check one change on several SQLite snapshots

One database may contain no counterexample to an incorrect query. In the
[retail example](../examples/retail/README.md) a join counts shipping once
per item line. Splitting an item across two lines reveals the mistake without
changing the purchase.

## Make a suite

Create a version 2 YAML file. Replace the single `database` field of a
[version 1 suite](local-suites.md) with a nonempty `snapshots` mapping.
Both formats use the same task definitions, policies and execution options.

```yaml
format_version: "2"
suite_id: retail
snapshots:
  single: single/orders.sqlite
  split: split/orders.sqlite
tasks:
  - task_id: tea-shipping
    question: What is the total shipping fee on orders containing tea?
    policy: bag
    reference_sql: |
      SELECT SUM(shipping_cents)
      FROM orders
      WHERE id IN (SELECT order_id FROM lines WHERE sku = 'TEA')
```

Each name must be a YAML string and is a public identifier. Use the same character rules as for task IDs,
and quote numeric or boolean-like keys. Each path must resolve inside the
suite directory. Use controlled, static databases with compatible schemas.
Avoid changing the files while a check is running.

Use the same `check` command as for a single database. The prediction files
still map task IDs to SQL strings or `ABSTAIN`. The checker reads both files
once and independently executes the trusted reference and both predictions
on each database. A gain on one snapshot cannot cancel a loss on another.

| Evidence | Default exit | With `--fail-on never` |
|---|---:|---:|
| All snapshots completed without a lost match | 0 | 0 |
| All snapshots completed and at least one lost a match | 1 | 0 |
| Any snapshot incomplete, even with a loss elsewhere | 2 | 2 |
| Unusable shared inputs or report destination | 2 | 2 |

Invalid predictions and abstentions remain scored outcomes. Invalid reference
queries, interrupted execution and truncated results make a comparison
incomplete. The checker continues after an individual snapshot fails. A shared
input error prevents the run. Check for a new report before interpreting a
process exit code.

## Read a report

- **JSON** contains `format_version: "2"`, `suite_id` and an ordered `snapshots`
  array. Each entry contains `snapshot_id` and either a complete version 1
  `report` or a redacted `error`. The report fingerprint includes the name and
  content of this snapshot and the shared suite definition. Reordering siblings
  does not change it. The fingerprint does not identify the predictions.
- **HTML** opens the offline Studio inspector. Select a completed snapshot to
  inspect its tasks. A saved report has no editable SQL or database access.
  To edit a prediction in live Studio, use a version 1 suite for the relevant
  database, then check the saved predictions on the full group.
- **Markdown** summarizes the run for a CI job. Keep identifiers non-sensitive
  in all three formats. No shared report includes SQL, questions or result rows.

## Use the Python API

From the directory where you created the retail example, run this code with
the package installed. Keep the distinction between a lost match and an
incomplete check when automating the result.

```python
from pathlib import Path

from schema_safe_bench.check import check_suite

root = Path("retail")
group = check_suite(root / "suite.yaml", root / "baseline.json", root / "candidate.json")
status = 0
for snapshot in group["snapshots"]:
    name = snapshot["snapshot_id"]
    if "error" in snapshot:
        print(name, "incomplete", snapshot["error"])
        status = 2
    elif lost := snapshot["report"]["regressions"]:
        print(name, "regressions", lost)
        status = max(1, status)
    else:
        print(name, "no lost matches")
raise SystemExit(status)
```

An invalid shared suite or prediction file may raise `CheckError`. Handle this
as an input failure in your integration. For an exact shell exit contract use
the CLI.
