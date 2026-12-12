"""A fully local five-question fixture with a hidden regression at constant accuracy."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

import yaml

from schema_safe_bench.check import Suite, SuiteTask


def create_shop(output: Path) -> None:
    """Create the example only in a new directory to preserve user inputs."""
    suite = Suite(
        format_version="1",
        suite_id="shop",
        database="shop.sqlite",
        tasks=[
            SuiteTask(
                task_id="paid",
                question="How much revenue came from paid orders?",
                reference_sql="SELECT SUM(amount) FROM orders WHERE status = 'paid'",
            ),
            SuiteTask(
                task_id="names",
                question="List the customer names on orders.",
                reference_sql="SELECT customer FROM orders",
                policy="set",
            ),
            SuiteTask(
                task_id="count",
                question="How many orders were placed?",
                reference_sql="SELECT COUNT(*) FROM orders",
            ),
            SuiteTask(
                task_id="refund",
                question="How many refunds were issued?",
                reference_sql="SELECT COUNT(*) FROM orders WHERE status = 'refunded'",
            ),
            SuiteTask(
                task_id="max",
                question="What was the largest paid order?",
                reference_sql="SELECT MAX(amount) FROM orders WHERE status = 'paid'",
            ),
        ],
    )
    baseline = {
        "paid": "SELECT SUM(amount) FROM orders WHERE status='paid'",
        "names": "SELECT customer FROM orders",
        "count": "SELECT COUNT(*) FROM orders",
        "refund": "ABSTAIN",
        "max": "SELECT MAX(price) FROM orders",
    }
    candidate = {
        "paid": "SELECT SUM(amount) FROM orders",
        "names": "SELECT DISTINCT customer FROM orders",
        "count": "SELECT COUNT(id) FROM orders",
        "refund": "SELECT COUNT(*) FROM orders WHERE status='refunded'",
        "max": "ABSTAIN",
    }
    output.mkdir(parents=True, exist_ok=False)
    with closing(sqlite3.connect(output / suite.database)) as conn:
        conn.executescript("""
            CREATE TABLE orders (
                id INTEGER PRIMARY KEY, customer TEXT, status TEXT, amount INTEGER
            );
            INSERT INTO orders VALUES
              (1,'Asha','paid',20), (2,'Asha','paid',30), (3,'Ben','refunded',90);
        """)
    (output / "suite.yaml").write_text(
        yaml.safe_dump(suite.model_dump(), sort_keys=False), encoding="utf-8"
    )
    for label, predictions in (("baseline", baseline), ("candidate", candidate)):
        (output / f"{label}.json").write_text(
            json.dumps(predictions, indent=2) + "\n", encoding="utf-8"
        )
