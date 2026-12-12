"""Create two synthetic order snapshots with the same purchases and shipping fees."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

import yaml

SEED = """
PRAGMA foreign_keys = ON;
CREATE TABLE orders (id INTEGER PRIMARY KEY, shipping_cents INTEGER NOT NULL);
CREATE TABLE lines (
    id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL REFERENCES orders(id),
    sku TEXT NOT NULL,
    quantity INTEGER NOT NULL
);
INSERT INTO orders VALUES (1, 500), (2, 500), (3, 900);
INSERT INTO lines VALUES (1, 1, 'TEA', 2), (2, 2, 'TEA', 1), (3, 3, 'MUG', 1);
"""

SPLIT_LINE = """
UPDATE lines SET quantity = 1 WHERE id = 1;
INSERT INTO lines VALUES (4, 1, 'TEA', 1);
"""


_SUITE = {
    "format_version": "1",
    "suite_id": "retail",
    "database": "orders.sqlite",
    "tasks": [
        {
            "task_id": "tea-shipping",
            "question": "How many cents in shipping fees did we collect on orders containing TEA?",
            "reference_sql": (
                "SELECT SUM(shipping_cents)\n"
                "FROM orders\n"
                "WHERE id IN (SELECT order_id FROM lines WHERE sku = 'TEA')\n"
            ),
            "policy": "bag",
        }
    ],
}
_PREDICTIONS = {
    "baseline": (
        "SELECT SUM(o.shipping_cents) FROM orders o "
        "WHERE EXISTS (SELECT 1 FROM lines l WHERE l.order_id = o.id AND l.sku = 'TEA')"
    ),
    "candidate": (
        "SELECT SUM(o.shipping_cents) FROM orders o JOIN lines l ON o.id = l.order_id "
        "WHERE l.sku = 'TEA'"
    ),
}


def create_retail(output: Path) -> None:
    """Build the shared suite and independently runnable single-snapshot suites."""
    output.mkdir(parents=True, exist_ok=False)
    snapshots = {}
    for name, extra in (("single", ""), ("split", SPLIT_LINE)):
        directory = output / name
        directory.mkdir()
        database = directory / "orders.sqlite"
        with closing(sqlite3.connect(database)) as connection:
            connection.executescript(SEED + extra)
        snapshots[name] = database.relative_to(output).as_posix()
        (directory / "suite.yaml").write_text(
            yaml.safe_dump(_SUITE, sort_keys=False), encoding="utf-8"
        )
    suite = {
        "format_version": "2",
        "suite_id": "retail",
        "snapshots": snapshots,
        "tasks": _SUITE["tasks"],
    }
    (output / "suite.yaml").write_text(yaml.safe_dump(suite, sort_keys=False), encoding="utf-8")
    for label, sql in _PREDICTIONS.items():
        (output / f"{label}.json").write_text(
            json.dumps({"tea-shipping": sql}, indent=2) + "\n", encoding="utf-8"
        )
