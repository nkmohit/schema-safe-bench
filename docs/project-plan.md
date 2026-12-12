# Product roadmap

Our [first adoption milestone](https://github.com/nkmohit/schema-safe-bench/issues/14)
is a developer independently identifying a previously unknown SQL regression.
The [shop](studio.md), [retail](../examples/retail/README.md) and
[recorded BIRD replay](smoke-audit.md) exercise the checker. A developer must
confirm a real catch in their own work for the milestone to count.

## What to test next

| Priority | Problem | Proposed change and evidence of success |
|---|---|---|
| 1 | A query can be right by accident on one fixture. | Run a suite on several named snapshots. Always finish the retail pair in either order. Show which snapshot exposes the overcount. Exit 2 for incomplete evidence, otherwise 1 for any lost match. |
| 2 | A green check can cover very few correct baseline answers. | Show baseline coverage and candidate failure counts in a redacted PR summary. Include checker and SQLite versions. Make a minimum coverage gate opt-in and preserve existing JSON readers. |
| 3 | Preparing the first suite requires hand-written YAML. | Generate a starter from a developer-approved test database or a small local CSV. Require a reviewed reference and a counterexample before activating each task. Never infer correctness from the candidate. |
| 4 | New users may lack prediction exports. | Provide a small example application that saves predictions before and after a prompt change. Test the workflow in a separate project with no checkout of this repository. |
| 5 | SQL behavior varies between engines. | Evaluate a second local engine only after a user shares a concrete use case. Require dialect-specific validation, time limits, comparison tests and fixture isolation first. |

## Evidence to collect

- Ask volunteers where they stopped between first install, their first private
  suite and a repeat check in CI. Collect only voluntary, sanitized reports.
- Track a confirmed regression separately from downloads or completed demos.
  If teams repeatedly request fixture design help, test a curated pack of
  counterexamples before building hosted services.
- Run browser checks and minimum dependency tests for releases. Keep the
  original-data replay distinct from the asset-free CI run. Prioritize moving
  those compatibility checks into CI as usage grows.

## Historical research plan

This plan orders work by dependency and research validity.

### Research boundary

SchemaSafeBench is a public evaluation harness over existing public text-to-SQL tasks. It does not create a new benchmark dataset, expose proprietary materials, fine-tune a model, or claim production database security.

## Stage A: Reproducible foundation

- [x] Python 3.12 package managed by `uv` with a committed lockfile.
- [x] Public-data and credential boundaries in documentation and ignore rules.
- [x] CI for formatting, linting, and offline tests.
- [x] Contribution, conduct, security, citation, and issue templates.
- [x] Versioned dataset, method, and run configuration directories.

Acceptance: a fresh checkout installs from the lockfile, the CLI starts, and CI needs neither benchmark downloads nor model credentials.

## Stage B: Dataset and catalog

- [x] Normalize common BIRD Mini-Dev JSON fields into typed tasks.
- [x] Filter the primary task set to one-statement read queries.
- [x] Create a deterministic task manifest independent of input ordering.
- [x] Discover database files without path traversal.
- [x] Extract SQLite tables, columns, primary keys, and foreign keys read-only.
- [x] Record the chosen upstream dataset revision and archive digest.
- [x] Generate the 20-task manifest from the acquired official assets.

Acceptance: one command validates the task file and another produces a stable machine-readable catalog for any configured database.

## Stage C: Safety and evaluation

- [x] Parse exactly one `SELECT` or read-only `WITH` query.
- [x] Reject mutation, unknown schema objects, blocked functions, and abstentions appropriately.
- [x] Require a successful validation result before execution.
- [x] Open SQLite read-only with query-only mode, an authorizer, a work budget, and a row cap.
- [x] Compare successful results with explicit ordered or bag semantics.
- [x] Preserve structured rejection and execution categories.
- [x] Cross-check result equivalence against the official BIRD evaluator on a public sample.

Acceptance: tests demonstrate that rejected SQL cannot reach the executor and equivalent results are recognized under the declared policy.

## Stage D: Schema context and generation contracts

- [x] Build table and column retrieval documents.
- [x] Implement deterministic BM25 retrieval.
- [x] Define dense retrieval through an injected embedding function.
- [x] Fuse lexical and dense ranks for the hybrid baseline.
- [x] Serialize schema packs with relevant join edges.
- [x] Version generation and one-repair prompt contracts.
- [x] Define a provider-neutral generator interface and offline replay adapter.
- [x] Add one hosted-model adapter after credentials and provider choice are configured locally.
- [x] Lock a deterministic B1 length-truncation policy with prompt-faithful schema traces.
- [x] Lock deterministic B2 BM25 ranking, tie-breaking, join-edge, and serialization rules.
- [x] Add evaluator-only prompt-visible schema-evidence measurement and reporting.
- [x] Record the embedding model identifier and immutable revision for dense runs.

Acceptance: prompts contain only the question and allowed schema context; gold SQL has no API path into generation or repair builders.

## Stage E: Auditable experiments

- [x] Evaluate saved predictions through the same validator, executor, and comparator used by provider runs.
- [x] Write non-overwriting JSONL traces and a structured run summary.
- [x] Record raw output separately from extracted candidate SQL.
- [x] Bound repair count in the trace schema.
- [x] Run and publish paired B0 and B1 smoke artifacts with representative failures.
- [x] Run and publish the B2 smoke artifact, schema evidence, and paired B0/B1 comparisons.
- [x] Lock the B3 dense-retrieval model, runtime, cache, ranking, and serialization policy.
- [x] Run and publish the B3 smoke artifact, schema evidence, and paired B0/B1/B2 comparisons.
- [x] Lock the B4 hybrid fusion, component-audit, tie-breaking, and serialization policy.
- [x] Run and publish the B4 smoke artifact, schema evidence, and paired B0/B1/B2/B3 comparisons.
- [x] Lock the B5 reranker model, candidate depth, scoring, ordering, audit, and leakage policy.
- [x] Run and publish B5 on the deterministic public smoke manifest.
- [x] Lock and publish B6 bounded repair on the deterministic public smoke manifest.
- [x] Lock and publish B7 deterministic abstention on the public smoke manifest.
- [x] Freeze the full evaluation configuration and publish its provider-free budget constraint.
- [ ] Publish raw distributable traces, aggregate tables, and representative failure cases.
- [ ] Add paired uncertainty and significance analysis only when complete paired predictions exist.

Acceptance: every reported number resolves to a task manifest, configuration, code revision, trace set, and aggregation policy.

## Stage F: Optional extensions

- [ ] Add a static result browser if it improves failure inspection.
- [ ] Replicate the frozen protocol with additional model families.
- [ ] Add Spider 2.0-Lite as a separately labelled stress evaluation.
- [ ] Add container packaging only after the native reproducibility path remains verified.

These extensions cannot change or obscure the primary BIRD protocol and must not block publication of honest negative findings.
