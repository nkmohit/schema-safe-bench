"""Checks spanning multiple controlled snapshots of the same SQLite schema."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
import yaml

from schema_safe_bench.check import CheckError, _load_suite, check_suite


@pytest.fixture
def inputs(tmp_path):
    suite = tmp_path / "suite.yaml"
    baseline = tmp_path / "before.json"
    candidate = tmp_path / "after.json"
    reference = "SELECT SUM(amount) FROM sales WHERE status='paid'"
    suite.write_text(
        yaml.safe_dump(
            {
                "format_version": "2",
                "suite_id": "sales",
                "snapshots": {"simple": "private-a.db", "refund": "private-b.db"},
                "tasks": [
                    {
                        "task_id": "revenue",
                        "question": "What is paid revenue?",
                        "reference_sql": reference,
                        "policy": "bag",
                    }
                ],
            },
            sort_keys=False,
        )
    )
    baseline.write_text(json.dumps({"revenue": reference}))
    candidate.write_text(json.dumps({"revenue": "SELECT SUM(amount) FROM sales"}))
    for name in ("private-a.db", "private-b.db"):
        with closing(sqlite3.connect(tmp_path / name)) as db, db:
            db.execute("CREATE TABLE sales (amount INTEGER, status TEXT)")
            db.execute("INSERT INTO sales VALUES (20001, 'paid')")
            if name == "private-b.db":
                db.execute("INSERT INTO sales VALUES (90009, 'refunded')")
    return suite, baseline, candidate


def set_snapshots(suite: Path, snapshots):
    spec = yaml.safe_load(suite.read_text())
    spec["snapshots"] = snapshots
    suite.write_text(yaml.safe_dump(spec, sort_keys=False))


def test_snapshot_order_does_not_affect_verdict_or_fingerprint(inputs):
    suite, baseline, _ = inputs
    report = check_suite(*inputs)
    assert set(report) == {"format_version", "suite_id", "snapshots"}
    assert report["format_version"] == "2" and report["suite_id"] == "sales"
    easy, hard = report["snapshots"]
    assert easy["snapshot_id"] == "simple" and hard["snapshot_id"] == "refund"
    for item in (easy, hard):
        assert set(item) == {"snapshot_id", "report"}
        assert item["report"]["format_version"] == "1"
        assert item["report"]["suite_id"] == "sales"
        assert item["report"]["baseline_correct"] == 1
        assert item["report"]["tasks"] == 1
    assert easy["report"]["candidate_correct"] == 1
    assert easy["report"]["regressions"] == []
    assert hard["report"]["candidate_correct"] == 0
    assert hard["report"]["regressions"] == ["revenue"]
    set_snapshots(suite, {"refund": "private-b.db", "simple": "private-a.db"})
    assert check_suite(*inputs)["snapshots"] == [hard, easy]
    corrected = check_suite(suite, baseline, baseline)
    assert all(item["report"]["regressions"] == [] for item in corrected["snapshots"])
    assert corrected["snapshots"][0]["report"]["suite_sha256"] == hard["report"]["suite_sha256"]
    exported = json.dumps(report)
    for item in (easy, hard):
        exported = exported.replace(item["report"]["suite_sha256"], "")
    for secret in ("SELECT", "What is", "private-", "refunded", "90009"):
        assert secret not in exported


def test_snapshot_identity_tracks_name_and_bytes(inputs):
    suite = inputs[0]
    set_snapshots(suite, {"one": "private-a.db", "two": "private-a.db"})
    one, two = check_suite(*inputs)["snapshots"]
    assert one["report"]["suite_sha256"] != two["report"]["suite_sha256"]
    with closing(sqlite3.connect(suite.parent / "private-a.db")) as db, db:
        db.execute("INSERT INTO sales VALUES (1, 'paid')")
    updated = check_suite(*inputs)["snapshots"][0]
    assert updated["report"]["suite_sha256"] != one["report"]["suite_sha256"]


def test_snapshot_failures_are_local_and_redacted(inputs, tmp_path):
    (tmp_path / "private-corrupt").write_text("private data is not SQLite")
    (tmp_path / "private-empty").touch()
    (tmp_path / "private-loop").symlink_to("private-loop")
    (tmp_path / "private-link").symlink_to(tmp_path.parent)
    set_snapshots(
        inputs[0],
        {
            "missing": "private-missing.db",
            "regressed": "private-b.db",
            "bad": "private-corrupt",
            "empty": "private-empty",
            "loop": "private-loop",
            "escape": "../private-outside.db",
            "link": "private-link/private.db",
            "absolute": str(tmp_path / "private-a.db"),
            "nul": "private\0.sqlite",
            "passed": "private-a.db",
        },
    )
    report = check_suite(*inputs)
    snapshots = report["snapshots"]
    assert len(snapshots) == 10
    assert snapshots[1]["report"]["regressions"] == ["revenue"]
    assert snapshots[-1]["report"]["candidate_correct"] == 1
    for item in [snapshots[0], *snapshots[2:-1]]:
        assert set(item) == {"snapshot_id", "error"}
        assert item["error"]
    assert "private" not in json.dumps(report)
    assert "SELECT" not in json.dumps(report)


def test_snapshots_use_same_suite_and_predictions_even_if_files_change(inputs, monkeypatch):
    from schema_safe_bench import check

    digest = check._database_digest

    def mutate_inputs(path):
        for source in inputs:
            source.write_text("{}")
        return digest(path)

    monkeypatch.setattr(check, "_database_digest", mutate_inputs)
    easy, hard = check_suite(*inputs)["snapshots"]
    assert easy["report"]["candidate_correct"] == 1
    assert hard["report"]["regressions"] == ["revenue"]


@pytest.mark.parametrize("invalid", [{}, {"bad id": "private.db"}, {"good": ""}, ["private.db"]])
def test_malformed_snapshot_mapping_rejects_whole_suite(inputs, invalid):
    set_snapshots(inputs[0], invalid)
    with pytest.raises(CheckError, match="snapshots") as exc:
        check_suite(*inputs)
    assert "private" not in str(exc.value)


def test_duplicate_snapshots_and_mixed_formats_fail_closed(inputs):
    suite = inputs[0]
    original = suite.read_text()
    suite.write_text(original.replace("  refund:", "  simple:"))
    with pytest.raises(CheckError, match="Duplicate field"):
        check_suite(*inputs)
    suite.write_text(original + "database: private.db\n")
    with pytest.raises(CheckError, match="Invalid suite"):
        check_suite(*inputs)


def test_invalid_shared_input_stops_before_any_checks(inputs):
    with pytest.raises(CheckError, match="check"):
        _load_suite(inputs[0])
    inputs[2].write_text("{}")
    with pytest.raises(CheckError, match="candidate"):
        check_suite(*inputs)


def test_invalid_numeric_snapshot_key_is_not_disclosed(inputs):
    set_snapshots(inputs[0], {987654321: "private.db"})
    with pytest.raises(CheckError, match="snapshots") as exc:
        check_suite(*inputs)
    assert "987654321" not in str(exc.value)


def test_missing_shared_files_report_category_only(inputs):
    suite, _, candidate = inputs
    candidate.unlink()
    with pytest.raises(CheckError, match="Cannot read candidate JSON"):
        check_suite(*inputs)
    suite.unlink()
    with pytest.raises(CheckError, match="Cannot read suite YAML"):
        check_suite(*inputs)


def test_incomplete_results_and_wal_do_not_hide_other_verdicts(inputs):
    suite, _, candidate = inputs
    settings = yaml.safe_load(suite.read_text())
    settings["execution"] = {"row_limit": 1}
    suite.write_text(yaml.safe_dump(settings, sort_keys=False))
    candidate.write_text(json.dumps({"revenue": "SELECT amount FROM sales"}))
    easy, hard = check_suite(*inputs)["snapshots"]
    assert easy["report"]["candidate_correct"] == 1
    assert "Incomplete prediction" in hard["error"]

    (suite.parent / "private-b.db-wal").write_bytes(b"pending")
    easy_again, unavailable = check_suite(*inputs)["snapshots"]
    assert easy_again == easy
    assert "static SQLite snapshot" in unavailable["error"]
