"""Adapters for schema_safe_bench.predictions.save_predictions."""

import re
from collections.abc import Callable

from sqlglot import exp, parse
from sqlglot.errors import SqlglotError


def _query(value: object) -> str:
    """Fail on prose or ambiguous outputs. The checker still validates and executes SQL."""
    if isinstance(value, str):
        if value.strip() == "ABSTAIN":
            return value
        if re.match(r"\s*(?:SELECT|WITH)\b", value, re.IGNORECASE):
            try:
                statements = parse(value, read="sqlite", error_message_context=0)
            except SqlglotError:
                pass
            else:
                # SQLite accepts comments after a single query terminator.
                if statements and isinstance(statements[-1], exp.Semicolon):
                    statements.pop()
                if len(statements) == 1:
                    query = statements[0]
                    if isinstance(query, (exp.Select, exp.SetOperation)) and query.selects:
                        return value
    raise ValueError("Expected one SQLite SELECT or WITH query, or ABSTAIN")


def langchain_sql(chain) -> Callable[[str], str]:
    """Use a trusted generation-only runnable with question input and plain SQL output."""

    def predict(question: str) -> str:
        return _query(chain.invoke({"question": question}))

    return predict


def _metadata_sql(metadata: dict) -> str:
    if not isinstance(metadata, dict):
        raise ValueError("Expected SQL-only metadata")
    query = _query(metadata.get("sql_query"))
    if metadata.get("result", query) != query:
        raise ValueError("Unexpected LlamaIndex SQL-only result")
    return query


def llamaindex_sql(database, llm) -> Callable[[str], str]:
    """Give the retriever a schema-only SQLDatabase and an explicit generator."""
    from llama_index.core.embeddings import MockEmbedding
    from llama_index.core.retrievers import NLSQLRetriever

    if not llm:
        raise ValueError("An explicit LLM is required")
    retriever = NLSQLRetriever(
        sql_database=database,
        llm=llm,
        sql_only=True,
        # Avoid resolving a default embedding provider. No vector search is used.
        embed_model=MockEmbedding(embed_dim=1),
    )

    def predict(question: str) -> str:
        _, metadata = retriever.retrieve_with_metadata(question)
        return _metadata_sql(metadata)

    return predict
