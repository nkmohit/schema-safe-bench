# Catch a SQL regression with LangChain or LlamaIndex

A rule for all orders starts answering questions about paid orders. Both SQL
queries execute. Only one excludes a refund worth 90. This example calls real
framework components with deterministic Python rules. No model, API key or
external database is needed.

## Install in a fresh directory

Use Bash in the directory containing `adapters.py`, `demo.py` and
`requirements.txt`. Install [uv](https://docs.astral.sh/uv/) first. These
commands download the released Python package and optional framework libraries.

```bash
uv venv --python 3.12
source .venv/bin/activate
uv pip install -r requirements.txt https://github.com/nkmohit/schema-safe-bench/releases/download/v0.5.0/schema_safe_bench-0.5.0-py3-none-any.whl
```

## Capture three application revisions

Use the same terminal. Run either command or both. Each creates a new
directory named after the framework. Keep the code files together and choose
a fresh working directory to repeat the exercise.

```bash
python demo.py langchain
python demo.py llamaindex
```

| Revision | Routing rule | Total |
|---|---|---:|
| `before.json` | Identify paid orders | 50 |
| `after.json` | Match any mention of orders first | 140 |
| `fixed.json` | Prioritize paid orders again | 50 |

## Check the results

Set `run=llamaindex` for the other framework. Run the checks separately.

```bash
run=langchain
schema-safe-bench check --suite "$run/suite.yaml" --baseline "$run/before.json" \
  --candidate "$run/after.json" --html "$run/regression.html"
```

Expect **exit 1** and a lost match on `paid`. Open `regression.html` locally.

```bash
schema-safe-bench check --suite "$run/suite.yaml" --baseline "$run/before.json" \
  --candidate "$run/fixed.json" --html "$run/fixed.html"
```

Expect **exit 0**. Exit 2 means an incomplete check. Investigate invalid inputs
or reused output paths before drawing conclusions.

## Adapt your application

Copy `adapters.py` beside your Python code. Start with the question-only JSON
from the [suite builder](https://github.com/nkmohit/schema-safe-bench/blob/main/docs/build-a-suite.md).
Choose one adapter and capture a new file for each revision.

```python
from pathlib import Path

from adapters import langchain_sql, llamaindex_sql
from schema_safe_bench.predictions import save_predictions

# Supply your trusted, generation-only component.
predict = langchain_sql(my_chain)
# Or use an empty SQLDatabase with your schema and an explicit local generator.
# predict = llamaindex_sql(my_schema_database, my_llm)
save_predictions(Path("questions.json"), Path("before.json"), predict)
```

- **LangChain Core 1.9.4** uses a [runnable](https://reference.langchain.com/python/langchain-core/runnables/base/RunnableLambda)
  that accepts `{"question": "..."}` and returns one SQL string. Convert chat
  messages to plain SQL in your chain. Exclude SQL execution tools.
- **LlamaIndex Core 0.14.26** uses [NLSQLRetriever](https://developers.llamaindex.ai/python/framework-api-reference/retrievers/sql/)
  with `sql_only=True`. It captures the parsed `sql_query` metadata. The
  retriever inspects the schema. Use an empty test database with only approved
  schema information. The example uses `MockLLM` and `MockEmbedding`.

The adapters require one plain SQLite SELECT or WITH query or literal
`ABSTAIN`. Shape or parser errors stop capture. Check that a new file exists
before scoring. If evaluating malformed SQL is important, pass your own raw
string callback to `save_predictions` instead. Only the checker validates
against the evaluation catalog and scores results.

Keep the suite, reference queries and row data out of generation. Review
question text, provider costs, callback behavior and tracing before connecting
your application. Keep saved SQL private and use fresh destinations on a
filesystem supporting hard links.
