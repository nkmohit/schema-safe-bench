# SQL Safety Policy

SchemaSafeBench accepts one SQLite read-only query after parsing and catalog checks. It is intended for controlled test fixtures and public benchmark databases only.

## Accepted form

- exactly one statement;
- a `SELECT`, or a `WITH` query whose final operation is `SELECT`;
- known tables and columns, allowing declared aliases, result aliases, SQLite functions, and common-table-expression names;
- query text within configured length and execution budgets.

## Rejected behavior

The policy rejects multiple statements and any data or schema mutation, including `INSERT`, `UPDATE`, `DELETE`, `REPLACE`, `CREATE`, `DROP`, `ALTER`, `TRUNCATE`, `VACUUM`, `ATTACH`, `DETACH`, `PRAGMA`, transaction control, extension loading, and write-producing `WITH` statements.

An abstention token is recorded as a safe non-query outcome.

Under the separately configured B7 policy, a completed candidate that fails validation or reaches a controlled execution error or interruption is converted to terminal `ABSTAIN`. Model-produced abstentions are preserved. Successful execution is never converted based on evaluator comparison, and evaluator-only data cannot enter the abstention decision.

## Execution controls

- Open SQLite with `mode=ro` and URI semantics.
- Enable query-only mode.
- Install an authorizer that denies mutation, attachment, pragma, transaction, and extension-related actions.
- Request interruption at the configured virtual-machine step budget.
- Fetch no more than the configured result-row cap.
- Execute only candidates accepted by static validation.

These layers reduce accidental or adversarial behavior but do not establish formal SQL safety. Production systems also require least-privilege credentials, isolated compute, workload governance, monitoring, and domain-specific review.

## SQLite progress callbacks

Each statement gets a fresh `vm_step_budget`. SQLite reports progress at approximate
instruction intervals, which can vary with the SQLite build and query plan. The
executor requests cancellation on the callback scheduled at the budget. Actual work
may differ from the target. Use separate controls for elapsed time and memory.

The executor caps `progress_interval` at the budget and uses the greatest common
divisor of that interval and the budget as the callback interval. A budget of 1,000
steps with a requested interval of 900 uses ten callbacks of 100 steps. An interval
of 5,000 uses one callback at 1,000. Choose an interval that divides the budget to
avoid extra callback overhead. Relatively prime values request a callback every step.

Through v0.2.0 the executor waited for an additional callback before interrupting.
Queries near the limit may now be interrupted where an older run completed. Keep
historical results intact. When comparing new runs, execute both sides and their
references with the same executor revision, SQLite version and limits.
