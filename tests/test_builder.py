"""Build real local suites from reviewed task records, without using model outputs."""

import csv
import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from schema_safe_bench.check import check_suite
from schema_safe_bench.cli import app

HEADER = ["task_id", "question", "policy", "reference_sql", "counterexample_sql"]
TASK = [
    "paid",
    'Paid, "net"\namount?',
    "bag",
    "SELECT sum(amount) FROM orders WHERE paid",
    "SELECT sum(amount) FROM orders /* deliberately wrong */",
]
ARGS = [
    "suite",
    "create",
    "--tasks",
    "cases.csv",
    "--database",
    "test db.sqlite",
    "--output",
    "private suite",
]


def records(*rows):
    with open("cases.csv", "w", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerows([HEADER, *rows])


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with closing(sqlite3.connect("test db.sqlite")) as db:
        db.executescript(
            "CREATE TABLE orders(amount, paid);INSERT INTO orders VALUES(10,1),(10,1),(9,0);"
        )
    records(TASK)
    return Path("private suite")


def build(*args):
    return CliRunner().invoke(app, [*ARGS, "--reviewed", *args])


def test_template_and_consent(project):
    runner = CliRunner()
    command = ["suite", "template", "--output", "blank.csv"]
    assert runner.invoke(app, command).exit_code == 0
    assert next(csv.reader(Path("blank.csv").read_text().splitlines())) == HEADER
    assert runner.invoke(app, command).exit_code == 2
    result = runner.invoke(app, ARGS)
    assert result.exit_code == 2 and "--reviewed" in result.output
    assert not project.exists()


def test_copy_and_question_export_are_independent(project):
    original = Path("test db.sqlite").read_bytes()
    records(
        TASK,
        [
            "yes",
            "Each amount?",
            "bag",
            "SELECT amount FROM orders",
            "SELECT DISTINCT amount FROM orders",
        ],
    )
    result = build("--suite-id", "2026")
    assert result.exit_code == 0, result.output
    assert "SELECT" not in result.output and "net" not in result.output
    assert Path("test db.sqlite").read_bytes() == original
    assert (project / "fixture.sqlite").read_bytes() == original
    assert (project / ".gitignore").read_text().strip() == "*"
    assert json.loads((project / "questions.json").read_text()) == {
        "paid": TASK[1],
        "yes": "Each amount?",
    }
    suite = project / "suite.yaml"
    assert "deliberately wrong" not in suite.read_text()
    assert yaml.safe_load(suite.read_text())["suite_id"] == "2026"
    assert build().exit_code == 2
    Path("test db.sqlite").unlink()
    before, after = Path("before.json"), Path("after.json")
    before.write_text(json.dumps({"paid": TASK[3], "yes": "SELECT amount FROM orders"}))
    after.write_text(json.dumps({"paid": TASK[4], "yes": "ABSTAIN"}))
    assert check_suite(suite, before, after)["regressions"] == ["paid", "yes"]


@pytest.mark.parametrize(
    "index,value",
    [
        (0, "invalid id"),
        (1, " "),
        (2, "unknown"),
        (3, "SELECT PRIVATE_CONTENT"),
        (3, "ABSTAIN"),
        (4, "ABSTAIN"),
        (4, "SELECT PRIVATE_CONTENT"),
        (4, "DELETE FROM orders"),
        (4, TASK[3]),
        (4, "SELECT 20"),
        (4, "SELECT abs(-9223372036854775808)"),
        (4, "SELECT amount FROM orders LIMIT 1\x00"),
    ],
)
def test_bad_case_does_not_publish_or_log_input(project, index, value):
    bad = [*TASK]
    bad[0] = "another"
    bad[index] = value
    records(TASK, bad)
    result = build()
    assert result.exit_code == 2, result.output
    for text in ("PRIVATE_CONTENT", "SELECT", "net", "DELETE", "9223372036854775808"):
        assert text not in result.output
    assert not project.exists()


def test_counterexample_must_distinguish_under_declared_policy(project):
    records(
        [
            "amount",
            "Amount?",
            "set",
            "SELECT amount FROM orders",
            "SELECT DISTINCT amount FROM orders",
        ]
    )
    result = build()
    assert result.exit_code == 2
    assert "amount" in result.output and "matches" in result.output
    assert not project.exists()


@pytest.mark.parametrize("rows", [[], [TASK, TASK], [TASK[:-1]], [[*TASK, "extra"]]])
def test_reject_invalid_task_table(project, rows):
    records(*rows)
    assert build().exit_code == 2
    assert not project.exists()


@pytest.mark.parametrize(
    "data",
    [
        b"private,private\n",
        b"\xff",
        b'task_id,question,policy,reference_sql,counterexample_sql\npaid,question,bag,sql,"unterminated',
    ],
)
def test_unreadable_records(project, data):
    Path("cases.csv").write_bytes(data)
    result = build()
    assert result.exit_code == 2 and "private,private" not in result.output
    assert not project.exists()


@pytest.mark.parametrize(
    "problem", ["wal", "journal", "not-sqlite", "empty", "link", "directory", "bad-id"]
)
def test_invalid_source_or_destination(project, problem):
    if problem in ("wal", "journal"):
        Path("test db.sqlite-" + problem).write_bytes(b"pending")
    if problem == "not-sqlite":
        Path("test db.sqlite").write_bytes(b"not SQLite")
    if problem == "empty":
        Path("test db.sqlite").write_bytes(b"")
    if problem == "link":
        project.symlink_to("nowhere")
    if problem == "directory":
        project.mkdir()
    result = build("--suite-id", "bad id" if problem == "bad-id" else "valid")
    assert result.exit_code == 2
    assert not (project / "suite.yaml").exists()
    assert not Path("nowhere").exists()


def test_wal_mode_failure_cleans_up(project):
    with closing(sqlite3.connect("test db.sqlite")) as db:
        db.execute("PRAGMA journal_mode=WAL")
    records([*TASK[:-1], TASK[3]])
    assert build().exit_code == 2
    assert not project.exists(), list(project.iterdir())


def test_changed_snapshot_is_not_accepted(project, monkeypatch):
    from schema_safe_bench import builder

    original = builder.shutil.copyfileobj

    def change_during_copy(source, target):
        original(source, target)
        with Path("test db.sqlite").open("ab") as f:
            f.write(b"changed")

    monkeypatch.setattr(builder.shutil, "copyfileobj", change_during_copy)
    assert build().exit_code == 2
    assert not project.exists()


def test_rollback_preserves_replaced_output(project, monkeypatch):
    original = Path.open

    def other_writer(path, *args, **kwargs):
        if path == project / "suite.yaml" and args[:1] == ("xb",):
            new = project / "theirs"
            new.write_text("keep")
            new.replace(project / "questions.json")
            path.write_text("another suite")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", other_writer)
    assert build().exit_code == 2
    assert (project / "questions.json").read_text() == "keep"
    assert (project / "suite.yaml").read_text() == "another suite"
    assert not (project / "fixture.sqlite").exists()


def test_fixture_collision_names_destination(project, monkeypatch):
    from schema_safe_bench import builder

    link = builder.os.link

    def collide(source, destination):
        destination.write_bytes(b"keep")
        link(source, destination)

    monkeypatch.setattr(builder.os, "link", collide)
    result = build()
    assert result.exit_code == 2
    assert f"Output already exists: {project / 'fixture.sqlite'}" in result.output
    assert (project / "fixture.sqlite").read_bytes() == b"keep"
