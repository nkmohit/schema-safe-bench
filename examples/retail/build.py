"""Create two synthetic order snapshots with the same purchases and shipping fees."""

import argparse
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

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


def build(output: Path) -> None:
    output.mkdir(parents=True, exist_ok=False)
    for name, extra in (("single", ""), ("split", SPLIT_LINE)):
        directory = output / name
        directory.mkdir()
        shutil.copyfile(Path(__file__).with_name("suite.yaml"), directory / "suite.yaml")
        with closing(sqlite3.connect(directory / "orders.sqlite")) as connection:
            connection.executescript(SEED + extra)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New directory for the example snapshots")
    args = parser.parse_args()
    build(args.output)
