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

Use Bash from the repository root with Python 3.12 and uv. The example builds
two synthetic SQLite databases locally. It needs no model or benchmark download.

```bash
(
set -e
uv sync --locked --dev
example=examples/retail
mkdir -p results/local
work=$(mktemp -d results/local/retail.XXXXXX)
uv run --locked python "$example/build.py" "$work/fixtures"
for snapshot in single split; do
  uv run --locked schema-safe-bench check \
    --suite "$work/fixtures/$snapshot/suite.yaml" \
    --baseline "$example/baseline.json" \
    --candidate "$example/candidate.json" \
    --json "$work/$snapshot.json" \
    --html "$work/$snapshot.html"
done
)
```

**The second check intentionally fails.** The shell exits with status 1 and
the reports stay in the new directory under `results/local`. For a green run,
use `baseline.json` for both inputs. An input error exits with status 2.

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
[build.py](build.py) and keep the suite and predictions fixed. Passing both
snapshots demonstrates agreement on these cases alone.
