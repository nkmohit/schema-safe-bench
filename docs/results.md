# Results

> **Historical study.** Use the [offline audit](smoke-audit.md) to inspect saved
> artifacts without databases or credentials. For an exact replay use the historical
> implementation and pinned assets in a separate checkout. Catalog v2 can change
> prompts and invalidate existing recordings. See [migration notes](evaluation-v2.md).
> The [local checker](local-suites.md) is independent of this study.

The repository publishes eight hosted pipeline smoke artifacts over the same committed 20-task BIRD Mini-Dev manifest. They are not complete benchmark scores.

- B0 full schema: 6 correct, 2 safe abstentions, 10 semantic mismatches, and 2 bounded-execution interruptions.
- B1 length-truncated schema: 4 correct, 6 safe abstentions, 7 semantic mismatches, and 3 validator rejections.
- B2 BM25 schema retrieval: 2 correct, 10 safe abstentions, 6 semantic mismatches, and 2 validator rejections.
- B3 dense schema retrieval: 3 correct, 9 safe abstentions, 7 semantic mismatches, and 1 validator rejection.
- B4 hybrid schema retrieval: 3 correct, 6 safe abstentions, 9 semantic mismatches, 1 validator rejection, and 1 bounded-execution interruption.
- B5 hybrid plus reranking: 2 correct, 8 safe abstentions, 8 semantic mismatches, and 2 validator rejections.
- B6 B4 plus bounded repair: 3 correct, 7 safe abstentions, 9 semantic mismatches, and 1 validator rejection.
- B7 B4 plus deterministic abstention: 3 correct, 8 safe abstentions, and 9 semantic mismatches.

The generated paired comparisons report configuration and implementation revisions, per-task transitions, schema context, evidence, token use, cost, and limitations. The B6 and B7 results link their controlled B4 comparisons and B0 context comparisons. Every number resolves to a task manifest, locked configuration, raw trace set, exact response recording, and aggregation command.
