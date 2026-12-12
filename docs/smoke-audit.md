# Audit the published smoke study offline

The [published study](results.md) contains eight methods applied to the same 20 questions.
You can check what changed between runs using only the files in the repository. This is
useful when a library upgrade changes validation or two retrievers appear to produce
different scores.

From the checkout root, install the locked Python 3.12 environment once and run the audit.

```bash
uv sync --locked --dev
uv run --locked --offline python scripts/audit_smoke.py
uv run --locked --offline python scripts/audit_smoke.py --json
```

The script reads the [task manifest](../data/processed/manifests/bird-minidev-select-smoke.json),
eight trace files and their [evidence reports](../results/schema-evidence-smoke).
It checks the trace hashes, manifest order and question and database identity before
reporting results. The JSON output contains task IDs, counts and validation transitions.
No database, credentials or model weights are required. The audit neither executes SQL
nor changes the historical records.

## Read the findings

Each cell in the method table lists task IDs. A dash means no cases were found.

| Column | What the audit checks | Observed in the saved sample |
|---|---|---|
| Drift | Run today's validator on the saved candidate with the recorded full B0 catalog. | Five rejections now pass validation. They are B1, B3 and B5 on 218, plus B2 and B6 on 116. Execution correctness remains unknown. |
| Reference gap | Check whether the recorded reference result was complete. | Reference queries 116 and 637 were interrupted in all methods. |
| Unsupported label | Find historical semantic mismatches without a complete reference result. | B3 and B5 on 637 have no basis for a semantic verdict. |
| Bag differs | Compare complete saved result pairs under both BIRD set equality and unordered, duplicate-sensitive bag equality with column counts. | B0 on 24 and B3 on 414 pass the set check and fail the bag check. |
| Unresolved joins | Check both endpoints of each foreign-key hint against the prompt-visible columns. | Ten B0–B5 packs contain missing endpoints. Including B6 and B7 copies brings this to 16. |

### Did a retrieval change cause a regression?

Of 120 B0–B5 requests, 98 have distinct request digests. Eight digests occur more than
once. The same recorded requests yielded different SQL on tasks 218, 244 and 414.
B6 and B7 reuse B4, so they are excluded from this count.

Task 414 is the only change in correctness in the
[B3 versus B5 comparison](../results/b3-vs-b5-openai-gpt-5-6-luna-smoke/README.md).
Both requests had the same digest, yet one candidate passed set equality and the other
failed. That score difference cannot establish an effect of reranking. Reusing a recorded
response for identical requests isolates the context change. Sampling multiple times
answers a different question about end-to-end variability.

### Replay task 414 with the regression checker

Run the [replay tests](../tests/test_saved_predictions.py) to execute the saved B3
and B5 predictions through [`check_suite`](local-suites.md#python-api).

```bash
uv run --locked --offline pytest -q -rs --no-cov tests/test_saved_predictions.py
```

The first test builds a fictional SQLite database. Two sets of 180 cards share a
language. The test asks about SUN alone, so its reference query returns the language
once. B3 returns it twice and B5 returns no rows. B3 passes set equality and B5
fails, so the checker flags a regression. Neither prediction passes bag equality.
The test passes when the checker reports those outcomes.

The second test uses the original question and reference from
`data/raw/bird-minidev/mini_dev_sqlite.json` and a temporary copy of the
`card_games` database from `dev_databases/` beside that file. It checks the same
verdicts on the original data. Without the [local assets](dataset-notes.md),
expect one pass and one skip. Neither test calls a model.

### How much schema did BM25 recover?

The audit reconstructs the table and column documents from B0 and ranks them with the
[recorded BM25 policy](../data/provenance/b2-bm25-schema-retrieval.json). Only the
question and schema are used for ranking. After the pack is constructed, the audit tests
whether every table and column named in the recorded B0 reference evidence is present.
Characters count only the serialized schema, summed across 20 prompts.

| Maximum hits | Questions with complete evidence | Schema characters |
|---:|---:|---:|
| 4 | 1 | 4,455 |
| 8 | 4 | 6,456 |
| 12 | 8 | 15,827 |
| 16 | 11 | 19,049 |
| 24 | 14 | 22,572 |
| 32 | 14 | 24,711 |
| 48 | 16 | 28,377 |
| 64 | 19 | 30,400 |

At 12 hits, the audit requires an exact match to all 20 saved B2 schema strings. For
that comparison and the character counts, it reconstructs the original join hints from
B0 whenever both tables are selected. This deliberately reproduces the historical
unresolved hints, including `League.None` on 1028, only inside the audit. New catalogs
can produce different text and different request digests.

Increasing the limit from 12 to 24 covers six more questions. Going from 24 to 32 adds
2,139 characters with no further coverage gain. These are observations on the smoke
sample. Reference identifiers are a proxy because other correct queries may use different
columns. No predictions were generated at the alternative depths, so their execution
accuracy is unknown.
