# Build your first suite from SQLite

Use a small, approved **test snapshot** and one question whose answer you can
verify independently. This workflow needs SchemaSafeBench 0.5.0 or a checkout
with `suite create`. It creates an ordinary [version 1 suite](local-suites.md).
There is no model call.

## Try a paid orders case

Start in an empty private directory with the CLI installed. Keep `tasks.csv`
outside version control. It contains trusted SQL and sits outside the generated
directory's ignore rules. Use a local filesystem that supports hard links.

If you're using a source checkout, prefix each CLI command with `uv run --locked`.

```bash
schema-safe-bench init --example shop
schema-safe-bench suite template --output tasks.csv
```

The shop contains two paid orders worth 20 and 30 and a refunded order worth 90.
The expected total is 50. A plausible wrong query sums all orders and returns 140.
Save the following as the **entire** contents of `tasks.csv`, including the header
already provided by the template.

```csv
task_id,question,policy,reference_sql,counterexample_sql
paid,What is the total amount of paid orders?,bag,SELECT SUM(amount) FROM orders WHERE status = 'paid',SELECT SUM(amount) FROM orders
```

Review the reference, the deliberately wrong query and the database you are
about to copy. Then run the builder.

```bash
schema-safe-bench suite create --database shop/shop.sqlite \
  --tasks tasks.csv --output evaluation --reviewed
```

The builder runs the reference twice to check reproducibility. The wrong query
must run successfully and produce a different result under the selected policy.
If every order were paid, this fixture could miss the missing filter and setup
would stop with exit 2. A deliberate difference proves the fixture separates
these queries. You still need to verify the expected answer yourself.

## Use your own snapshot

1. Use a closed, static SQLite test database. Replace `shop/shop.sqlite` with
   its path. The builder copies the **entire database**, including tables you
   do not query. Use a sanitized fixture and a new private output directory.
2. Add one CSV record per question. Use UTF-8 and the exact header above.
   Quote fields containing commas, newlines or double quotes and double embedded
   quotes. Use a plain text editor for untrusted CSV. Choose a unique public
   task ID and [comparison policy](local-suites.md#specify-the-comparison).
3. Supply independent reference SQL and a plausible wrong query. For example,
   omit a filter, duplicate a join or remove a required ordering. Review every
   record before using `--reviewed`. Optionally set `--suite-id` to a public
   name instead of the default `local`.
4. If setup fails, fix the record or add distinguishing data and retry. Pending
   SQLite journals, truncated results, invalid SQL and indistinguishable queries
   prevent setup. Existing destinations are never reused.

## Use the result

- `evaluation/suite.yaml` holds the reviewed questions, references and policies.
  Keep this file and the copied `fixture.sqlite` in the evaluator.
- `evaluation/questions.json` maps task IDs to questions. Use only this export
  and your application's approved schema context to generate predictions.
  Review question text before sharing it with any provider.
- The generated `.gitignore` excludes the directory contents by default. Store
  the original CSV separately and privately. It contains both SQL queries.
  Counterexamples stay out of the suite and both sets of predictions.

Save actual application responses for the same questions in `before.json`
and `after.json` as [task ID to SQL mappings](local-suites.md).
The builder creates neither file. From the parent of `evaluation/`, run

```bash
schema-safe-bench check --suite evaluation/suite.yaml \
  --baseline evaluation/before.json --candidate evaluation/after.json \
  --summary evaluation/review.md --html evaluation/review.html
```

Review the [exit codes](local-suites.md#use-in-ci) before interpreting a check.
Repeat setup in a fresh directory after changing the source data or tasks.
