"""Contract tests for the question-only application adapter."""

import json
import os
import re
import sqlite3
import subprocess
import sys
import traceback
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock

import pytest
import yaml

from schema_safe_bench.check import CheckError, check_suite
from schema_safe_bench.predictions import save_predictions


@pytest.fixture
def questions(tmp_path):
    path = tmp_path / "questions.json"
    path.write_text('{"snow":"City with snow ☃?", "007":"Second?"}', encoding="utf-8")
    return path


def test_capture_reads_questions_once_without_ids_and_preserves_answers(questions, tmp_path):
    output = tmp_path / "new folder" / "answers.json"
    seen = []

    def predict(text):
        seen.append(text)
        assert not output.exists()
        questions.unlink(missing_ok=True)
        return "  SELECT '☃'  " if len(seen) == 1 else "ABSTAIN"

    assert save_predictions(questions, output, predict) is None
    assert seen == ["City with snow ☃?", "Second?"]
    assert json.loads(output.read_text(encoding="utf-8")) == {
        "snow": "  SELECT '☃'  ",
        "007": "ABSTAIN",
    }
    assert list(output.parent.iterdir()) == [output]


@pytest.mark.parametrize(
    "raw",
    [
        b'{"a":"SECRET","a":"repeat"}',
        b'{"a":"SECRET","bad id":"two"}',
        b'{"a":"SECRET","b":false}',
        b'{"a":"SECRET","b":" "}',
        b'{"a":"SECRET","b":{"reference_sql":"SELECT private"}}',
        b'{"a":"SECRET","b":"\\ud800"}',
        b'{"a":"SECRET","b":"\xff"}',
        b"{}",
        b"[]",
        b"not JSON SECRET",
    ],
)
def test_question_errors_precede_any_callbacks(questions, tmp_path, raw):
    questions.write_bytes(raw)
    predict = Mock()
    output = tmp_path / "answers.json"
    with pytest.raises(CheckError) as error:
        save_predictions(questions, output, predict)
    predict.assert_not_called()
    assert "SECRET" not in "".join(traceback.format_exception(error.value))
    assert not output.exists()


@pytest.mark.parametrize("occupied", ["existing", "dangling", "directory"])
def test_occupied_destination_stops_before_prediction(questions, tmp_path, occupied):
    output = tmp_path / "answers.json"
    if occupied == "existing":
        output.write_text("retain")
    elif occupied == "dangling":
        output.symlink_to(tmp_path / "missing")
    else:
        output.mkdir()
    predict = Mock()
    with pytest.raises(FileExistsError):
        save_predictions(questions, output, predict)
    predict.assert_not_called()
    if occupied == "existing":
        assert output.read_text() == "retain"
    if occupied == "dangling":
        assert output.is_symlink() and not output.exists()


@pytest.mark.parametrize("bad", [None, 123, " ", "\x1c", "\ud800", RuntimeError("SECRET")])
def test_callback_failure_is_redacted_and_does_not_publish(questions, tmp_path, bad):
    predict = Mock(side_effect=["SELECT 'SECRET'", bad])
    with pytest.raises(CheckError, match="007") as error:
        save_predictions(questions, tmp_path / "out.json", predict)
    assert "SECRET" not in "".join(traceback.format_exception(error.value))
    assert list(tmp_path.iterdir()) == [questions]


def test_late_collision_leaves_other_writer_intact(questions, tmp_path):
    output = tmp_path / "concurrent.json"

    def predict(_):
        if not output.exists():
            output.write_text("other writer")
        return "ABSTAIN"

    with pytest.raises(FileExistsError):
        save_predictions(questions, output, predict)
    assert output.read_text() == "other writer"
    assert set(tmp_path.iterdir()) == {questions, output}


def test_documented_application_captures_lost_match(tmp_path):
    guide = Path(__file__).resolve().parents[1] / "docs/prediction-capture.md"
    (example,) = re.findall(r"```python\n(.*?)\n```", guide.read_text(), re.S)
    question = "What is the total amount of paid orders?"
    (tmp_path / "questions.json").write_text(json.dumps({"paid": question}))
    # Capture with no database, suite, or reference available in the app directory.
    subprocess.run(
        [sys.executable, "-c", example],
        cwd=tmp_path,
        check=True,
        env={k: v for k, v in os.environ.items() if k not in {"OPENAI_API_KEY", "PYTHONPATH"}},
    )
    with closing(sqlite3.connect(tmp_path / "fixture.sqlite")) as db:
        db.executescript("""
            CREATE TABLE orders(amount INTEGER, status TEXT);
            INSERT INTO orders VALUES (50, 'paid'), (90, 'refund');
        """)
    suite = tmp_path / "suite.yaml"
    suite.write_text(
        yaml.safe_dump(
            {
                "format_version": "1",
                "suite_id": "orders",
                "database": "fixture.sqlite",
                "tasks": [
                    {
                        "task_id": "paid",
                        "question": question,
                        "reference_sql": (
                            "SELECT SUM(CASE WHEN status='paid' THEN amount END) FROM orders"
                        ),
                    }
                ],
            }
        )
    )
    report = check_suite(suite, tmp_path / "before.json", tmp_path / "after.json")
    assert report["regressions"] == ["paid"]
    assert report["cases"][0]["candidate"] == "different"
