# Hosted Generation and Cost Control

> **Historical study.** Use the [offline audit](smoke-audit.md) to inspect saved
> artifacts without databases or credentials. For an exact replay use the historical
> implementation and pinned assets in a separate checkout. Catalog v2 can change
> prompts and invalidate existing recordings. See [migration notes](evaluation-v2.md).
> The [local checker](local-suites.md) is independent of this study.

SchemaSafeBench's first hosted path uses OpenAI's Responses API with `gpt-5.6-luna`. The adapter implements the existing provider-neutral generator contract; evaluator, validator, execution, and result-comparison code remain provider independent.

## Locked B0 through B7 configurations

The committed smoke configurations are [`configs/runs/b0-openai-luna-smoke.yaml`](../configs/runs/b0-openai-luna-smoke.yaml), [`configs/runs/b1-openai-luna-smoke.yaml`](../configs/runs/b1-openai-luna-smoke.yaml), [`configs/runs/b2-openai-luna-smoke.yaml`](../configs/runs/b2-openai-luna-smoke.yaml), [`configs/runs/b3-openai-luna-smoke.yaml`](../configs/runs/b3-openai-luna-smoke.yaml), [`configs/runs/b4-openai-luna-smoke.yaml`](../configs/runs/b4-openai-luna-smoke.yaml), [`configs/runs/b5-openai-luna-smoke.yaml`](../configs/runs/b5-openai-luna-smoke.yaml), [`configs/runs/b6-openai-luna-smoke.yaml`](../configs/runs/b6-openai-luna-smoke.yaml), and [`configs/runs/b7-openai-luna-smoke.yaml`](../configs/runs/b7-openai-luna-smoke.yaml). They record:

- provider and Responses API endpoint;
- requested model identifier and the model identifier returned by the API;
- prompt version, temperature, reasoning effort, and output-token cap;
- input, cached-input, and output token usage;
- request latency and estimated token cost;
- `store: false`, so the project does not request server-side response storage;
- configuration digest and Git software revision.

The B0 prompt contains only the public question and the database's full schema catalog. B1 changes only the schema context with `catalog-character-prefix-v1`. B2 applies `bm25-schema-documents-v1`, B3 applies `bge-dense-schema-documents-v1`, B4 applies `bm25-bge-rrf-schema-documents-v1` over the complete B2 and B3 rankings, and B5 reranks a frozen top-48 B4 candidate set with `cross-encoder/ms-marco-MiniLM-L6-v2`. These policies are described in [the experiment protocol](experiment-protocol.md#methods). Reference SQL, reference results, task evidence, and evaluator-derived schema labels remain evaluator-only.

B6 reuses B4's committed first pass and permits one repair only for validator rejection or a controlled SQLite error or interruption. Its separate recording is stage-bound and request-digest checked. Eligibility never consults reference SQL, result comparison, task evidence, or schema-evidence labels. Replays require both the exact B4 first-pass artifacts and exact eligible repair responses.

B7 reuses the same committed B4 first pass and adds no hosted request. It preserves model abstentions and enforces `ABSTAIN` only for validator rejection or controlled SQLite error or interruption. The B4 recording remains the exact replay source; B7 fails closed if its configuration, trace, recording, or safety outcome drifts.

## Local B3 through B5 model preparation

Install both optional stacks when preparing a live B3, B4, or B5 run, then cache and verify the configured immutable snapshots:

```bash
uv sync --extra dense --extra openai --dev
uv run schema-safe-bench retrieval cache-model \
  --config configs/runs/b5-openai-luna-smoke.yaml
```

For B5, the command prepares both the BGE embedding snapshot and the cross-encoder reranker snapshot. It verifies the configured dimensions, tokenizer ceilings, and committed file digests. The hosted runner uses `local_files_only: true`; it cannot silently refresh either model during retrieval or reranking. The ignored cache is `.cache/schema-safe-bench/huggingface` and is not a distributable benchmark artifact.

## Local credential setup

Install the hosted extra and create the ignored environment file:

```bash
uv sync --extra openai --dev
cp .env.example .env
chmod 600 .env
```

Set `OPENAI_API_KEY` only in `.env`. Never commit the file, print the key, place it in a run configuration, or add it to a trace.

## Spend ceiling

The runner enforces a cumulative local ceiling of `$95.00`, below the project's `$100` maximum. It also limits this smoke run to `$5.00`.

Before any missing request is sent, the runner calculates a conservative reservation using UTF-8 prompt bytes plus the configured maximum output tokens. The complete set of missing requests must fit both limits. After every API response, actual token usage is priced and written atomically to the ignored ledger at `.cache/schema-safe-bench/openai-spend.json` before the response recording is updated.

The historical pricing table is specific to `gpt-5.6-luna`: `$1.00` per million input tokens, `$0.10` per million cached-input tokens, and `$6.00` per million output tokens. The guard also applies the published long-context multipliers when input exceeds `272000` tokens. A different model is rejected until its pricing is explicitly added and verified. Local accounting covers calls made by this runner; configure a matching provider-side project budget as an independent safeguard and do not delete the local ledger between hosted runs.

The machine-readable pricing and API provenance is recorded in [`data/provenance/openai-gpt-5.6-luna.json`](../data/provenance/openai-gpt-5.6-luna.json).

The complete B0-B7 configurations are frozen separately under
[`configs/runs/full`](../configs/runs/full). Their provider-free preflight preserves the `$5`
run and `$95` cumulative caps and does not authorize hosted execution. The full runs are blocked
because B0-B6 exceed the atomic per-run reservation even though the aggregate reservation plus
the ledger remains below the project maximum. See
[the full-evaluation freeze](full-evaluation-freeze.md) for the exact per-method constraint.

## Live generation and deterministic replay

Before planning a new paid run, verify current provider pricing independently and
review the project's spending limits. The local accounting uses historical rates.
Use only one writer for the local ledger. Do not point new live runs at the
committed output or recording paths.

A new, separately reviewed configuration with fresh paths can be run as follows.

```bash
uv run schema-safe-bench run hosted \
  --config results/local/new-hosted-run.yaml
```

Use the corresponding committed run configuration for B1 through B7. B0 through B5 use the same first-pass prompt contract. B6 preserves the B4 first pass and adds the separately versioned repair prompt. B7 preserves the B4 first pass and adds only deterministic terminal abstention. All methods retain the documented task manifest, validator, executor, and evaluator policy.

Each successful response is saved atomically to the configured recording. A rerun validates the request digest and reuses that response without making another API call. To require a fully offline path, use a different output path:

```bash
uv run schema-safe-bench run hosted \
  --config configs/runs/b0-openai-luna-smoke.yaml \
  --replay-only \
  --output results/local/b0-luna-replay/trace.jsonl
```

Replay fails if any task is missing or if the question, schema pack, prompt version, model, or generation settings change. This prevents stale responses from being silently evaluated under a different request contract.

After a trace is complete, schema evidence can be regenerated without provider dependencies or credentials:

```bash
uv run schema-safe-bench results schema-evidence \
  --trace results/b2-openai-gpt-5-6-luna-smoke/trace.jsonl \
  --tasks data/raw/bird-minidev/mini_dev_sqlite.json \
  --databases data/raw/bird-minidev/dev_databases \
  --output results/schema-evidence-smoke/b2.json
```

The report records the source trace digest and derives required identifiers only inside evaluation. It never modifies the recorded request or response.

## Verified smoke artifact

The committed live run resolves both the requested and returned model identifiers to `gpt-5.6-luna` and links every trace to implementation revision `d9d89a025058c4561e41cca0a711c9082048b05e`.

| Record | Value |
|---|---:|
| Tasks | 20 |
| Correct | 6 |
| Semantic mismatches | 10 |
| Safe abstentions | 2 |
| Bounded-execution interruptions | 2 |
| Input tokens | 11588 |
| Output tokens | 1311 |
| Estimated token cost | `$0.019454` |

The digest-checked replay reproduced the same summary for all 20 tasks without adding a ledger entry. The generated SQL, model metadata, schema packs, validation outcomes, execution outcomes, and official-compatible comparisons are available in [`results/b0-openai-gpt-5-6-luna-smoke`](../results/b0-openai-gpt-5-6-luna-smoke/README.md).

The committed B1 run links every trace to implementation revision `12d81ff81573ebf60a5f43078b2a687e51943839` and records:

| Record | Value |
|---|---:|
| Tasks | 20 |
| Correct | 4 |
| Semantic mismatches | 7 |
| Safe abstentions | 6 |
| Validator rejections | 3 |
| Input tokens | 6381 |
| Output tokens | 1169 |
| Estimated token cost | `$0.013395` |

The [paired B0-versus-B1 artifact](../results/b0-vs-b1-openai-gpt-5-6-luna-smoke/README.md) is generated from the raw traces. It records lower context, token use, and cost for B1 alongside two correctness regressions and no correctness improvements.

The committed B2 run links every trace to implementation revision `719d6a812cd37c7e6d4e504f3c09c5b0d977be9e` and records:

| Record | Value |
|---|---:|
| Tasks | 20 |
| Correct | 2 |
| Semantic mismatches | 6 |
| Safe abstentions | 10 |
| Validator rejections | 2 |
| Input tokens | 6102 |
| Output tokens | 906 |
| Estimated token cost | `$0.011538` |

The B2 trace records all 240 ranked retrieval hits and evaluator-only schema evidence. The [B0-versus-B2](../results/b0-vs-b2-openai-gpt-5-6-luna-smoke/README.md) and [B1-versus-B2](../results/b1-vs-b2-openai-gpt-5-6-luna-smoke/README.md) artifacts preserve paired outcomes, context, evidence, token use, cost, and interpretation limits.

The committed B3 run links every trace to implementation revision `59677d0d897198b10cf728d49e7a45a7c88173b3` and records:

| Record | Value |
|---|---:|
| Tasks | 20 |
| Correct | 3 |
| Semantic mismatches | 7 |
| Safe abstentions | 9 |
| Validator rejections | 1 |
| Input tokens | 6695 |
| Output tokens | 767 |
| Estimated token cost | `$0.011297` |

Every B3 trace preserves its 12 ranked dense hits, cosine scores, selected identifiers, embedding model and revision, document and query embedding digests, serialized schema pack, request digest, generation metadata, and evaluator outcomes. The [B0-versus-B3](../results/b0-vs-b3-openai-gpt-5-6-luna-smoke/README.md), [B1-versus-B3](../results/b1-vs-b3-openai-gpt-5-6-luna-smoke/README.md), and [B2-versus-B3](../results/b2-vs-b3-openai-gpt-5-6-luna-smoke/README.md) artifacts preserve the paired descriptive results.

The committed B4 run links every trace to implementation revision `1dee8779062d14837f930603bda1b93fde9870fd` and records:

| Record | Value |
|---|---:|
| Tasks | 20 |
| Correct | 3 |
| Semantic mismatches | 9 |
| Safe abstentions | 6 |
| Validator rejections | 1 |
| Bounded-execution interruptions | 1 |
| Input tokens | 6502 |
| Output tokens | 1098 |
| Estimated token cost | `$0.013090` |

Every B4 trace preserves its 12 fused hits, raw BM25 and cosine scores, component ranks, reciprocal-rank contributions, fused scores, embedding digests, selected identifiers, serialized schema pack, request digest, generation metadata, and evaluator outcomes. The paired B0-through-B3 comparisons are linked from the [B4 result](../results/b4-openai-gpt-5-6-luna-smoke/README.md).

The committed B5 run links every trace to implementation revision `793b615134274d3f2b782920065a6bf192396b28` and records:

| Record | Value |
|---|---:|
| Tasks | 20 |
| Correct | 2 |
| Semantic mismatches | 8 |
| Safe abstentions | 8 |
| Validator rejections | 2 |
| Execution errors or interruptions | 0 |
| Input tokens | 5366 |
| Output tokens | 784 |
| Estimated token cost | `$0.010070` |

Every B5 trace preserves up to 48 reranked candidates, all B4 component scores, ranks, and reciprocal-rank contributions, raw cross-encoder logits, pre- and post-rerank ranks, selected status, both local model revisions and digests, serialized schema pack, request digest, generation metadata, and evaluator outcomes. The paired B0-through-B4 comparisons are linked from the [B5 result](../results/b5-openai-gpt-5-6-luna-smoke/README.md).

The committed B6 run links every trace to implementation revision `52c1232c6b86413f8ea7d7b7daad4246aba70c7f` and records:

| Record | Value |
|---|---:|
| Tasks | 20 |
| Correct | 3 |
| Semantic mismatches | 9 |
| Safe abstentions | 7 |
| Validator rejections | 1 |
| Execution errors or interruptions | 0 |
| Eligible / attempted repairs | 2 / 2 |
| Reused first-pass cost | `$0.013090` |
| Incremental repair cost | `$0.001678` |
| Total B6 token cost | `$0.014768` |

Every B6 trace preserves the B4 request digest, candidate, schema pack, and generation; normalized repair cause; stage-bound repair digest and generation when eligible; final validation, execution, comparison, and evaluator-only evidence. The [B4 controlled comparison](../results/b4-vs-b6-openai-gpt-5-6-luna-smoke/README.md) reports unchanged correctness and the two terminal-state transitions.

The committed B7 run links every trace to implementation revision `9061bf3e77d8cf9239fed2f76298f41e963c767a` and records:

| Record | Value |
|---|---:|
| Tasks | 20 |
| Correct | 3 |
| Semantic mismatches | 9 |
| Model / enforced abstentions | 6 / 2 |
| Validator rejections | 0 |
| Execution errors or interruptions | 0 |
| Abstention coverage | 40% |
| New hosted requests | 0 |
| Incremental token cost | `$0.000000` |
| Total treatment token cost | `$0.013090` |

Every B7 trace preserves the B4 request digest, candidate, schema pack, generation, first-pass safety outcome, normalized enforcement cause, and terminal decision. The [B4 controlled comparison](../results/b4-vs-b7-openai-gpt-5-6-luna-smoke/README.md) reports unchanged correctness and the two unsafe-terminal-to-abstention transitions.

## Limitations

- Token cost is calculated from API-reported usage and the checked Luna price table; it does not include taxes, account credits, or unrelated provider usage.
- An interrupted provider request can still be billable even when no complete response is returned. The margin between the local ceiling and the project maximum is retained for this class of uncertainty.
- Temperature zero and reasoning effort `none` reduce sampling and reasoning cost, but hosted output is not claimed to be bit-for-bit deterministic. The committed recording is the deterministic replay source.
- The current model catalog exposes `gpt-5.6-luna` as the available identifier and the API returned that same identifier; no distinct dated Luna snapshot was available to pin for this run.
- The local B3-through-B5 embedding snapshot and B5 reranker snapshot are revision-pinned and digest-checked, but exact floating-point reproducibility is guaranteed only for the documented CPU, dependency, precision, and thread settings.
- The 20-task run is a smoke baseline, not a complete BIRD benchmark result or a cross-model comparison.
