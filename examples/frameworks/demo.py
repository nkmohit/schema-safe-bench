"""Run a synthetic regression through a real framework with local rules and no provider."""

import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path

import yaml
from adapters import langchain_sql, llamaindex_sql

from schema_safe_bench.predictions import save_predictions

QUESTION = "What is the total amount of paid orders?"
SCHEMA = "CREATE TABLE orders(amount INTEGER, status TEXT)"


def generate(question: str, revision: str) -> str:
    if revision == "after" and "orders" in question.lower():
        # A broader routing rule now swallows the more specific paid-orders question.
        return "SELECT SUM(amount) FROM orders"
    if "paid orders" in question.lower():
        if revision == "fixed":
            return "SELECT SUM(amount) FROM orders WHERE status = 'paid'"
        return "SELECT SUM(amount) FROM orders WHERE status IN ('paid')"
    return "ABSTAIN"


def capture(root: Path, factory) -> None:
    questions = root / "questions.json"
    questions.write_text(json.dumps({"paid": QUESTION}), encoding="utf-8")
    for revision in ("before", "after", "fixed"):
        save_predictions(questions, root / f"{revision}.json", factory(revision))


def run_langchain(root: Path) -> None:
    from langchain_core.runnables import RunnableLambda
    from langsmith import tracing_context

    def factory(revision):
        chain = RunnableLambda(lambda inputs: generate(inputs["question"], revision))
        return langchain_sql(chain)

    with tracing_context(enabled=False):
        capture(root, factory)


def run_llamaindex(root: Path) -> None:
    from llama_index.core import SQLDatabase
    from llama_index.core.llms import CompletionResponse, MockLLM
    from sqlalchemy import create_engine

    engine = create_engine("sqlite://")
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql(SCHEMA)
        database = SQLDatabase(engine)

        def factory(revision):
            class LocalRules(MockLLM):
                def complete(self, prompt, **kwargs):
                    return CompletionResponse(text=generate(prompt, revision))

            return llamaindex_sql(database, LocalRules())

        capture(root, factory)
    finally:
        engine.dispose()


def create_evaluator(root: Path) -> None:
    # Only the evaluator owns rows and a trusted reference, created after capture.
    with closing(sqlite3.connect(root / "fixture.sqlite")) as db:
        db.executescript(SCHEMA + "; INSERT INTO orders VALUES (50,'paid'), (90,'refunded');")
    suite = {
        "format_version": "1",
        "suite_id": "orders",
        "database": "fixture.sqlite",
        "tasks": [
            {
                "task_id": "paid",
                "question": QUESTION,
                "policy": "bag",
                "reference_sql": "SELECT SUM(CASE WHEN status='paid' THEN amount END) FROM orders",
            }
        ],
    }
    (root / "suite.yaml").write_text(yaml.safe_dump(suite), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("framework", choices=["langchain", "llamaindex"])
    args = parser.parse_args()
    output = Path(args.framework)
    if output.exists() or output.is_symlink():
        parser.error("Choose a fresh working directory. Existing outputs are never reused.")
    output.mkdir(mode=0o700)
    runner = run_langchain if args.framework == "langchain" else run_llamaindex
    runner(output)
    create_evaluator(output)
    print(f"Captured three revisions under {output}/. Run the checks in README.md.")
