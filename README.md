# SchemaSafeBench

[![CI](https://github.com/nkmohit/schema-safe-bench/actions/workflows/ci.yml/badge.svg)](https://github.com/nkmohit/schema-safe-bench/actions/workflows/ci.yml)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**Catch regressions in AI-generated SQL before merging a change.** Compare two files
of saved SQL predictions against trusted reference queries on a local SQLite fixture.
See which answers broke, even when the overall score stayed flat.

[Releases](https://github.com/nkmohit/schema-safe-bench/releases) · [Write a suite](docs/local-suites.md) · [Use in CI](docs/local-suites.md#use-in-ci) ·
[Python API](docs/local-suites.md#python-api) · [Research](#bird-mini-dev-research) ·
[Contribute](CONTRIBUTING.md)

## Try it

Run the published wheel directly with [uv](https://docs.astral.sh/uv/) in an empty directory.

```bash
uvx --python 3.12 --from https://github.com/nkmohit/schema-safe-bench/releases/download/v0.2.0/schema_safe_bench-0.2.0-py3-none-any.whl schema-safe-bench demo --html shop.html
```

Open `shop.html` to explore the result. Use a new report path for each run.

### Run from source

Use Python 3.12 and [uv](https://docs.astral.sh/uv/). After installation, the demo
and local checks run offline without model credentials or benchmark downloads.

```bash
git clone https://github.com/nkmohit/schema-safe-bench.git
cd schema-safe-bench
uv sync --locked
uv run --locked schema-safe-bench demo --html results/local/demo.html
```

Open `results/local/demo.html` in a browser. In this synthetic shop, **both versions
score 3/5**. The candidate fixes refund counting but includes a refunded order in
paid revenue, changing the answer from **50 to 140**. It also drops a repeated
customer name. The report flags the duplicate even though that task accepts a set.

![Shop report showing the paid revenue regression, refund improvement and duplicate-sensitive disagreement](docs/assets/shop-report.png)

## Reproduce the failure

Create an editable example and run the same check you would use in CI.

```bash
uv run --locked schema-safe-bench init --example shop --output results/local/shop
uv run --locked schema-safe-bench check \
  --suite results/local/shop/suite.yaml \
  --baseline results/local/shop/baseline.json \
  --candidate results/local/shop/candidate.json
```

**Expected exit code 1.** The `paid` task lost a match. In
`results/local/shop/candidate.json`, change the value of `paid` to
`"SELECT SUM(amount) FROM orders WHERE status = 'paid'"`. Rerun just the
`check` command. The candidate now scores 4/5 and the check exits 0.

For your own test, export a JSON object mapping each task ID to one SQLite query
or `ABSTAIN` from each version of your application. Pick whether duplicates and
order matter per question. [The suite guide](docs/local-suites.md) includes the
input format, CI behavior and a Python example.

Use controlled, static test data. The checker validates SQL and opens SQLite
read-only. A match on one fixture can still be accidental. Review [execution
limits](docs/safety-policy.md) and [security guidance](SECURITY.md) before use.
Local check reports omit questions, SQL and result rows. Choose non-sensitive
suite and task IDs because these remain visible.

### Try a second database

In the [retail example](examples/retail/README.md), a join totals shipping correctly
until an order has two lines for the same product. Test the same predictions on
both synthetic fixtures to see a hidden 50% overcount.

## BIRD Mini-Dev research

[Audit the saved results offline](docs/smoke-audit.md) or read the
[evaluation migration notes](docs/evaluation-v2.md).

The original study compares schema retrieval, validation, one bounded repair and
abstention against full-schema prompting. The committed results cover **20 smoke
tasks**. The [500-task study](docs/full-evaluation-freeze.md) remains incomplete.
Review [readiness](results/full-evaluation-readiness.json) before planning a run.

<details>
<summary>Historical results on the same 20 questions using gpt-5.6-luna</summary>

| Method | Schema policy | Correct | Accuracy |
|---|---|---:|---:|
| [B0](results/b0-openai-gpt-5-6-luna-smoke/README.md) | Full schema | 6 | 30% |
| [B1](results/b1-openai-gpt-5-6-luna-smoke/README.md) | 1,000-character prefix | 4 | 20% |
| [B2](results/b2-openai-gpt-5-6-luna-smoke/README.md) | BM25 | 2 | 10% |
| [B3](results/b3-openai-gpt-5-6-luna-smoke/README.md) | Dense retrieval | 3 | 15% |
| [B4](results/b4-openai-gpt-5-6-luna-smoke/README.md) | Hybrid retrieval | 3 | 15% |
| [B5](results/b5-openai-gpt-5-6-luna-smoke/README.md) | Hybrid plus reranking | 2 | 10% |
| [B6](results/b6-openai-gpt-5-6-luna-smoke/README.md) | B4 plus one repair | 3 | 15% |
| [B7](results/b7-openai-gpt-5-6-luna-smoke/README.md) | B4 plus abstention | 3 | 15% |

These [recorded outcomes](docs/results.md) use [BIRD set equality](docs/evaluator-compatibility.md).
The references for tasks 116 and 637 were interrupted. The historical B3 and B5
mismatch labels for 637 therefore lack a complete reference result. Catalog v2
resolves implicit foreign keys, which can change prompt text and invalidate prior
request digests. The table preserves the original counts.

</details>

[Architecture](docs/architecture.md) · [Protocol](docs/experiment-protocol.md) ·
[Data preparation](data/README.md) · [Reproduction](docs/reproducibility.md) ·
[Hosted generation](docs/hosted-generation.md) · [Citation](CITATION.cff)

## Contributing

Caught a regression in your project? [Share a sanitized account](https://github.com/nkmohit/schema-safe-bench/issues/new?template=regression-caught.yml)
of what changed and how you verified it. Keep private SQL and raw traces local.
We also welcome [synthetic test cases, bug reports and documentation fixes](CONTRIBUTING.md).
