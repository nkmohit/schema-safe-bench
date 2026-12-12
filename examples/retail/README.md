# Catch a double-counted shipping fee

A generated query should total shipping fees on orders containing tea. Each order
has one shipping fee. What happens if the same product appears on two lines in
one order?

| Snapshot | Order 1 | Order 2 | Baseline | Candidate | Check exit |
|---|---|---|---:|---:|---:|
| single | One line of two teas | One tea | 1,000¢ | 1,000¢ | 0 |
| split | Two lines of one tea each | One tea | 1,000¢ | 1,500¢ | 1 |

Both qualifying orders paid 500¢ for shipping. A third order contains only a mug.
The [candidate](candidate.json) joins orders to matching lines, so the second tea
line adds another 500¢. The [baseline](baseline.json) checks whether each order
contains tea and counts its fee once. Using `SUM(DISTINCT shipping_cents)` would
also fail here because the two qualifying orders paid identical fees.

## Run locally or in CI

With SchemaSafeBench 0.4.0 or later installed, create an editable example
in a fresh directory. From a source checkout use `uv run --locked` before each
command. No model, API key or benchmark download is needed.

```bash
schema-safe-bench init --example retail
schema-safe-bench check \
  --suite retail/suite.yaml \
  --baseline retail/baseline.json \
  --candidate retail/candidate.json \
  --json results/retail.json \
  --html results/retail.html \
  --summary results/retail.md
```

**Expected exit code 1.** Open `results/retail.html` and compare the two
snapshots. The same query matches the reference on `single` and loses that
match on `split`. Changing their order does not affect the overall result.

The root [version 2 suite](../../docs/snapshots.md) shares its questions and
prediction files across both snapshots. Each subdirectory also has its own
version 1 suite, so you can edit SQL in a live session against either snapshot.

```bash
schema-safe-bench studio --suite retail/split/suite.yaml \
  --baseline retail/baseline.json --candidate retail/candidate.json
```

If a database is missing or unusable, the combined check returns 2 and still
reports outcomes on the other snapshot. Use a fresh report path for each run.
The original `build.py` entry point uses the same fixture builder.

## Try a different prediction

Keep the same two prediction files for both snapshots. Point `--baseline` and
`--candidate` at local JSON files with the exact task ID from [the suite](suite.yaml).
For example, try this corrected candidate, which removes duplicate order IDs
before joining.

```json
{
  "tea-shipping": "SELECT SUM(o.shipping_cents) FROM orders o JOIN (SELECT DISTINCT order_id FROM lines WHERE sku = 'TEA') t ON t.order_id = o.id"
}
```

Use the question and schema as generation inputs. Keep the reference SQL in the
evaluator. To extend the example, change one data property at a time in
[the fixture builder](../../src/schema_safe_bench/retail.py) and keep the suite and predictions fixed. Passing both
snapshots demonstrates agreement on these cases alone.
