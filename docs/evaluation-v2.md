# Migrating evaluation and replay to 0.2

New runs resolve SQLite join keys differently and distinguish missing evidence from
a wrong answer. Treat the files under `results/` as historical observations. Keep
those files intact and write regenerated reports to new paths under `results/local/`.

## Which result can I trust?

A complete execution succeeds without reaching the row cap. A comparison can
establish equivalence or a difference only when **both** executions are complete.
Read `comparison.comparable` before using `comparison.equivalent`. A value of
`false` for comparable means there is no verdict. The reason and both execution
records explain why. The BIRD set-equality policy and total task denominator remain
unchanged. A failed candidate still has its own execution or validation outcome.
A truncated reference now fails `dataset verify`, and verification reports with
counts inconsistent with their individual checks are rejected.

One example is task 637 in B3 and B5. The candidate query finished and the
reference was interrupted. The saved trace still says `semantic_mismatch`. Reading
it with the current trace model derives `comparable=false` from the execution
records. A new paired report shows `comparison_unavailable` for that outcome,
`unavailable` for its correctness transition, and the task ID under
`unavailable_task_ids`. That list is omitted if empty. The task is never credited
as a win or a regression. The historical correct counts do not change.

Run this example from the checkout with no databases or provider credentials.

```bash
uv run --locked schema-safe-bench results compare \
  --baseline results/b3-openai-gpt-5-6-luna-smoke/trace.jsonl \
  --treatment results/b5-openai-gpt-5-6-luna-smoke/trace.jsonl \
  --baseline-evidence results/schema-evidence-smoke/b3.json \
  --treatment-evidence results/schema-evidence-smoke/b5.json \
  --output results/local/b3-b5-current.json
```

The command compares stored outcomes. It does not execute queries or revalidate
candidate SQL. It requires matching task IDs, questions and database IDs, and
checks comparison policies where both verdict records exist. If supplied, the two
evidence reports must match the exact bytes of their own trace files and their
task membership. Even a newline change requires regenerating that file's evidence.
In Python, use `schema_safe_bench.reporting.compare_trace_files` for these byte
checks. The lower-level `compare_paired_runs` accepts already parsed objects and
cannot check the original file digest. Matching database IDs alone do not prove
that two database snapshots had identical contents.

## What changes on a fresh run?

- Catalog version 2 resolves an implicit `REFERENCES parent` to the parent's
  primary key in declaration order within the key, including composite keys.
  Unknown endpoints and inconsistent key widths fail catalog extraction. New
  prompts can differ from the published ones, including references to
  `League.None` or `Country.None` in the original football schema.
- A bounded schema pack stops before a partial declaration and only exposes
  join edges between visible columns. A limit too small for the first declaration
  raises a configuration error. Column names in validation evidence now use
  catalog spelling. An unterminated string produces a parse rejection.
- B6 and B7 check that recorded B4 candidate SQL agrees with the recorded response,
  task and fresh validation and execution status before taking a policy action.
  Failed and incomplete provider generations have validation status `unavailable`,
  never execute as candidates and cannot trigger a repair. B7 records the
  decision `provider_failure` separately from model and enforced abstentions.
- A wheel reports `schema-safe-bench@<version>` as its software revision. An
  editable source checkout uses its own Git revision when available, independent
  of the directory from which the command runs.

For a new study, verify the snapshots and limits again, preserve the original
recordings and generate a new configuration with separate artifact paths. A
changed prompt must produce a new request digest. Replay-only failures indicate
that a recording cannot be reused under those inputs. Do not edit a digest to
force a match. To reproduce the original study exactly, use the implementation
revision recorded in the corresponding trace and its pinned assets. A new
comparison of saved traces does not demonstrate that a fresh run would obtain
the same accuracy.
