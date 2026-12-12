"""Replay the published task 414 SQL through the public offline checker."""

import json
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml

from schema_safe_bench.check import check_suite
from schema_safe_bench.datasets import find_database, load_bird_tasks
from schema_safe_bench.reporting import load_traces

RESULTS = Path(__file__).resolve().parents[1] / "results"


def _assert_regression(root: Path, question: str, reference_sql: str) -> None:
    suite = {
        "format_version": "1",
        "suite_id": "saved-414",
        "database": "card_games.sqlite",
        "tasks": [
            {
                "task_id": "414",
                "question": question,
                "reference_sql": reference_sql,
                "policy": "set",
            }
        ],
    }
    path = root / "suite.yaml"
    path.write_text(yaml.safe_dump(suite), encoding="utf-8")
    for method in ("b3", "b5"):
        traces = load_traces(RESULTS / f"{method}-openai-gpt-5-6-luna-smoke/trace.jsonl")
        row = next(trace for trace in traces if trace.task_id == "414")
        assert row.db_id == "card_games" and row.method_id == method.upper()
        (root / f"{method}.json").write_text(
            json.dumps({"414": row.candidate_sql}), encoding="utf-8"
        )

    report = check_suite(path, root / "b3.json", root / "b5.json")
    assert report["regressions"] == ["414"]
    (case,) = report["cases"]
    assert case["policy"] == "set" and case["change"] == "regression"
    assert case["baseline"] == "match" and case["candidate"] == "different"
    assert case["baseline_bag_match"] is False and case["candidate_bag_match"] is False


def test_saved_predictions_on_fictional_cards(tmp_path: Path) -> None:
    # Both sets have 180 cards and share a language. Only SUN is in scope.
    with closing(sqlite3.connect(tmp_path / "card_games.sqlite")) as db, db:
        db.executescript("""
            CREATE TABLE cards (setCode TEXT);
            CREATE TABLE set_translations (setCode TEXT, language TEXT, translation TEXT);
            INSERT INTO set_translations VALUES ('SUN', 'Miri', 'Sol'), ('MOON', 'Miri', 'Luna');
        """)
        db.executemany("INSERT INTO cards VALUES (?)", [("SUN",), ("MOON",)] * 180)

    _assert_regression(
        tmp_path,
        "Which languages is the SUN set translated into?",
        "SELECT language FROM set_translations WHERE setCode = 'SUN'",
    )


def test_saved_predictions_on_bird(bird_minidev_assets: Path) -> None:
    tasks = load_bird_tasks(bird_minidev_assets / "mini_dev_sqlite.json")
    task = next(task for task in tasks if task.task_id == "414")
    assert task.db_id == "card_games"
    source = find_database(bird_minidev_assets / "dev_databases", task.db_id)
    wal = source.with_name(source.name + "-wal")
    assert not wal.exists() or wal.stat().st_size == 0, "Use a static BIRD snapshot"
    with TemporaryDirectory() as directory:
        root = Path(directory)
        shutil.copyfile(source, root / "card_games.sqlite")
        _assert_regression(root, task.question, task.reference_sql)
