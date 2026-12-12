# Dataset Notes

> **Historical study.** Use the [offline audit](smoke-audit.md) to inspect saved
> artifacts without databases or credentials. For an exact replay use the historical
> implementation and pinned assets in a separate checkout. Catalog v2 can change
> prompts and invalidate existing recordings. See [migration notes](evaluation-v2.md).
> The [local checker](local-suites.md) is independent of this study.

## Primary source

SchemaSafeBench targets the public BIRD Mini-Dev SELECT-only task set. Upstream sources:

- [BIRD Mini-Dev repository](https://github.com/bird-bench/mini_dev)
- [BIRD Mini-Dev dataset](https://huggingface.co/datasets/birdsql/bird_mini_dev)
- [BIRD benchmark](https://bird-bench.github.io/)

The benchmark provides SQLite databases, natural-language questions, schema metadata, and reference SQL. Upstream evidence may inform task understanding only when the experiment configuration explicitly allows it; reference SQL and results always remain evaluator-only.

The selected task records are pinned to Hugging Face revision `f65faf4ae3b638c1fa6df1d3370c8d92c8366301`. Archive and task-file digests are recorded in [`data/provenance/bird-minidev.json`](../data/provenance/bird-minidev.json). The committed smoke manifest contains 20 deterministic task IDs selected with seed `2026`; its verification report confirms that every selected reference query passes the project validator and executes successfully against the prepared SQLite assets.

## Local data policy

- Store downloaded assets under `data/raw/`.
- Do not commit databases or full upstream dataset archives.
- Record the upstream source, dataset revision, checksums when available, and local preparation command.
- Keep SELECT-only and CRUD-oriented task sets separate.
- Commit only distributable synthetic fixtures and small metadata manifests.

## Optional stress source

Spider 2.0-Lite may be used as a separately labelled enterprise-context stress evaluation after the primary BIRD pipeline is reproducible. Its protocol and results must not be merged with BIRD aggregates.
