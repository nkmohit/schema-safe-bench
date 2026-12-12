# SchemaSafeBench

[![CI](https://github.com/nkmohit/schema-safe-bench/actions/workflows/ci.yml/badge.svg)](https://github.com/nkmohit/schema-safe-bench/actions/workflows/ci.yml)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**Catch regressions in AI-generated SQL before merging a change.** Compare two files
of saved SQL predictions against trusted reference queries on a local SQLite fixture.
See which answers broke, even when the overall score stayed flat.

[Interactive demo](https://nkmohit.github.io/schema-safe-bench/) · [Studio](docs/studio.md) · [Agent skill](docs/agent-skill.md) · [Releases](https://github.com/nkmohit/schema-safe-bench/releases) · [Build a suite](docs/build-a-suite.md) · [Use in CI](docs/local-suites.md#use-in-ci) ·
[Python API](docs/local-suites.md#python-api) · [Research](#bird-mini-dev-research) ·
[Contribute](CONTRIBUTING.md)

## Try it

[**Run the interactive demo in your browser**](https://nkmohit.github.io/schema-safe-bench/).
Restore a missing filter to fix a revenue total, or switch to shipping fees
and see how splitting one order exposes a double count. Both examples use
recorded results from synthetic SQLite fixtures. No account or installation is needed.

[Download the interactive Studio preview](https://github.com/nkmohit/schema-safe-bench/releases/download/v0.5.0/studio.html)
and open it in your browser. Select **paid**, then **Preview revenue fix**.
This standalone page uses recorded results. You can also open a saved JSON report.

![Studio shows a lost revenue match next to the two SQL predictions](docs/assets/studio.png)

### Edit and rerun SQL

Start in an empty directory with [uv](https://docs.astral.sh/uv/). Run these Bash
commands in the same terminal. The first run downloads the release and its
dependencies. The checks use local data and need no API key.

```bash
wheel=https://github.com/nkmohit/schema-safe-bench/releases/download/v0.5.0/schema_safe_bench-0.5.0-py3-none-any.whl
uvx --python 3.12 --from "$wheel" schema-safe-bench studio
```

Choose **Use baseline** on the paid task, then **Run checks**. The candidate
goes from 3/5 to 4/5. Studio uses a private loopback session. Keep its URL
private and press Ctrl+C in the terminal to stop it. [Use your own suite](docs/studio.md#work-on-your-own-predictions).

### Check your application

1. [Open the task worksheet](https://github.com/nkmohit/schema-safe-bench/releases/download/v0.5.0/task-worksheet.html)
   in a browser. Pair a trusted answer with a plausible mistake, such as a
   missing filter. Export the reviewed cases as a private CSV.
2. [Build a suite](docs/build-a-suite.md) from that CSV and a static SQLite
   test snapshot. Setup stops if the wrong query still gives the right answer.
3. [Capture predictions](docs/prediction-capture.md) from two versions of your
   application using the exported questions. Compare them in Studio or CI.

[Download the paid orders starter](https://github.com/nkmohit/schema-safe-bench/releases/download/v0.5.0/paid-orders.zip)
for a synthetic Python application, reviewed task CSV and [walkthrough](examples/paid-orders/README.md).
No model key is needed.

For [LangChain and LlamaIndex](docs/frameworks.md), try the
[framework examples](https://nkmohit.github.io/schema-safe-bench/frameworks.zip).
Both use real framework components and deterministic local generators.

### Use a coding agent

Install from the [Claude Code marketplace](docs/agent-skill.md#install-through-the-claude-code-marketplace)
hosted by this repository or use the portable skill ZIP.

[Download the SQL Regression Check skill](https://github.com/nkmohit/schema-safe-bench/releases/download/v0.5.0/sql-regression-check.zip)
and follow the [project installation guide](docs/agent-skill.md). Try this prompt
with an agent that has access to your approved local test files.

> Use $sql-regression-check with suite.yaml. Compare before.json to after.json.
> Which answers regressed, and what should I check before merging?

### Generate a shareable report

```bash
uvx --python 3.12 --from "$wheel" schema-safe-bench demo --html shop.html
```

Open `shop.html` in a browser. Use a fresh report path for each run.
You can also [download the sample HTML report](https://github.com/nkmohit/schema-safe-bench/releases/download/v0.5.0/shop.html)
and explore it offline without installing Python.

In this synthetic shop, **both versions score 3/5**. The candidate fixes refund
counting but includes a refunded order in paid revenue, changing the answer
from **50 to 140**. It also drops a repeated customer name. The report flags
the duplicate even though that task accepts a set.

## Reproduce the failure

Create an editable example and run the same check you would use in CI. Keep
using the release URL in `$wheel`. These commands create a new shop directory.

```bash
uvx --python 3.12 --from "$wheel" schema-safe-bench init --example shop
uvx --python 3.12 --from "$wheel" schema-safe-bench check \
  --suite shop/suite.yaml \
  --baseline shop/baseline.json \
  --candidate shop/candidate.json
```

**Expected exit code 1.** The `paid` task lost a match. In `shop/candidate.json`,
replace just the `paid` line with the following, keeping its trailing comma.

```text
  "paid": "SELECT SUM(amount) FROM orders WHERE status = 'paid'",
```

Rerun the `check` command without repeating `init`. The candidate now scores
**4/5** and the check exits **0**.

For your own test, export a JSON object mapping each task ID to one SQLite query
or `ABSTAIN` from each version of your application. Pick whether duplicates and
order matter per question. [The suite guide](docs/local-suites.md) includes the
input format, CI behavior and a Python example.

Use controlled, static test data. The checker validates SQL and opens SQLite
read-only. A match on one fixture can still be accidental. Review [execution
limits](docs/safety-policy.md) and [security guidance](SECURITY.md) before use.
Local check reports omit questions, SQL and result rows. Choose non-sensitive
suite, snapshot and task IDs because these remain visible.

### Run from source

For development or research, use the repository's Python 3.12 environment.

```bash
git clone https://github.com/nkmohit/schema-safe-bench.git
cd schema-safe-bench
uv sync --locked
uv run --locked schema-safe-bench demo --html results/local/demo.html
```

From the checkout root, replace `uvx --python 3.12 --from "$wheel"` with
`uv run --locked` in the examples above to run the checked-out code.

### Try a second database

In the [retail example](examples/retail/README.md), a join totals shipping correctly
until an order has two lines for the same product. Test the same predictions on
both synthetic fixtures to see a hidden 50% overcount. [Open the saved comparison](https://github.com/nkmohit/schema-safe-bench/releases/download/v0.5.0/retail.html)
or [download the Markdown job summary](https://github.com/nkmohit/schema-safe-bench/releases/download/v0.5.0/retail.md).

Use the same `$wheel` as above and fresh output paths.

```bash
uvx --python 3.12 --from "$wheel" schema-safe-bench init --example retail
uvx --python 3.12 --from "$wheel" schema-safe-bench check \
  --suite retail/suite.yaml --baseline retail/baseline.json \
  --candidate retail/candidate.json --html retail.html --summary retail.md
```

**Expected exit code 1.** In `retail.html`, switch between `single` and `split`.
Only the split order lost a match. Use [named snapshots](docs/snapshots.md)
for your own test cases and [publish a job summary](docs/local-suites.md#publish-a-job-summary)
so reviewers can see which task failed. An incomplete snapshot returns 2 even
if a different snapshot found a regression.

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

[Roadmap](docs/project-plan.md) · [Architecture](docs/architecture.md) · [Protocol](docs/experiment-protocol.md) ·
[Data preparation](data/README.md) · [Reproduction](docs/reproducibility.md) ·
[Hosted generation](docs/hosted-generation.md) · [Citation](CITATION.cff)

## Contributing

Caught a regression in your project? [Share a sanitized account](https://github.com/nkmohit/schema-safe-bench/issues/new?template=regression-caught.yml)
of what changed and how you verified it. Keep private SQL and raw traces local.
We also welcome [synthetic test cases, bug reports and documentation fixes](CONTRIBUTING.md).
