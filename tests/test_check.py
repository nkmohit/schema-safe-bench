"""Contract tests for the public offline check API and CI exit codes."""

import json
import sqlite3
import sys
from contextlib import closing
from types import SimpleNamespace

import pytest
import yaml
from typer.testing import CliRunner

from schema_safe_bench.catalog import extract_catalog
from schema_safe_bench.check import CheckError, check_suite
from schema_safe_bench.cli import app
from schema_safe_bench.shop import create_shop
from schema_safe_bench.validation import SqlValidator


@pytest.fixture
def shop(tmp_path):
    folder = tmp_path / "shop"
    create_shop(folder)
    return folder


def _check(shop, *options):
    return CliRunner().invoke(
        app,
        [
            "check",
            "--suite",
            str(shop / "suite.yaml"),
            "--baseline",
            str(shop / "baseline.json"),
            "--candidate",
            str(shop / "candidate.json"),
            *options,
        ],
    )


def _report(shop):
    return check_suite(shop / "suite.yaml", shop / "baseline.json", shop / "candidate.json")


def _change_json(path, **changes):
    obj = json.loads(path.read_text())
    obj.update(changes)
    path.write_text(json.dumps(obj))


def test_demo_works_offline_outside_a_checkout(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    for _ in range(2):
        result = CliRunner().invoke(app, ["demo"])
        assert result.exit_code == 0
        assert "Baseline 3/5" in result.stdout and "Candidate 3/5" in result.stdout
        assert "Regressions: paid" in result.stdout
        assert "duplicate-sensitive" in result.stdout
    assert not list(tmp_path.iterdir())


def test_init_and_ci_workflow(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    result = runner.invoke(app, ["init", "--example", "shop"])
    assert result.exit_code == 0
    shop = tmp_path / "shop"
    assert _check(shop).exit_code == 1
    assert _check(shop, "--fail-on", "never").exit_code == 0
    _change_json(shop / "candidate.json", paid="SELECT SUM(amount) FROM orders WHERE status='paid'")
    assert runner.invoke(app, ["init"]).exit_code == 2  # never overwrite local edits
    result = _check(shop)
    assert result.exit_code == 0
    assert "Regressions: none" in result.stdout
    assert "Improvements: refund" in result.stdout


def test_redacted_report_for_flat_score_regression(shop, tmp_path):
    output = tmp_path / "new" / "report.json"
    result = _check(shop, "--json", str(output))
    assert result.exit_code == 1
    report = json.loads(output.read_text())
    assert report == _report(shop)
    assert report["tasks"] == 5
    assert report["baseline_correct"] == report["candidate_correct"] == 3
    assert report["regressions"] == ["paid"]
    assert report["improvements"] == ["refund"]
    case = report["cases"][1]
    assert case["task_id"] == "names" and case["change"] == "unchanged"
    assert case["baseline_bag_match"] is True and case["candidate_bag_match"] is False
    assert report["cases"][4]["baseline"] == "invalid"
    assert report["cases"][4]["candidate"] == "abstained"
    for private in ("Asha", "Ben", "SELECT", "How much revenue", "shop.sqlite"):
        assert private not in result.output + output.read_text()


def test_render_receives_same_redacted_data_and_preserves_existing_reports(
    shop, tmp_path, monkeypatch
):
    # The CLI serializes a single report, independent of the renderer implementation.
    monkeypatch.setitem(
        sys.modules, "schema_safe_bench.reporting.html", SimpleNamespace(render_report=json.dumps)
    )
    output = tmp_path / "report.html"
    other = tmp_path / "other.json"
    assert _check(shop, "--html", str(output)).exit_code == 1
    assert json.loads(output.read_text()) == _report(shop)
    output.write_text("retained")
    assert _check(shop, "--html", str(output), "--json", str(other)).exit_code == 2
    assert output.read_text() == "retained" and not other.exists()
    assert _check(shop, "--html", str(other), "--json", str(other)).exit_code == 2
    assert not other.exists()


@pytest.mark.parametrize(
    ("policy", "candidate", "regression"),
    [
        ("bag", "SELECT customer FROM orders ORDER BY id DESC", False),
        ("ordered", "SELECT customer FROM orders ORDER BY id DESC", True),
        ("bag", "SELECT DISTINCT customer FROM orders", True),
        ("set", "SELECT DISTINCT customer FROM orders", False),
        ("set", "ABSTAIN", True),
        ("bag", "SELECT nonexistent FROM orders", True),
        ("bag", "SELECT missing_fn(customer) FROM orders", True),
    ],
)
def test_task_policy(shop, policy, candidate, regression):
    suite = shop / "suite.yaml"
    contents = yaml.safe_load(suite.read_text())
    ordered = "SELECT customer FROM orders ORDER BY id"
    contents["tasks"][1].update(policy=policy, reference_sql=ordered)
    suite.write_text(yaml.safe_dump(contents))
    _change_json(shop / "baseline.json", names=ordered)
    _change_json(shop / "candidate.json", names=candidate)
    assert ("names" in _report(shop)["regressions"]) is regression


@pytest.mark.parametrize(
    "bad",
    [
        '{"paid":"a","paid":"b"}',
        '{"paid":"SQL"}',
        "[]",
        "invalid JSON",
    ],
)
def test_prediction_file_errors_fail_closed(shop, bad):
    (shop / "candidate.json").write_text(bad)
    result = _check(shop, "--fail-on", "never")
    assert result.exit_code == 2
    assert "candidate" in result.output


@pytest.mark.parametrize("change", [{"paid": None}, {"paid": "  "}, {"extra": "SELECT 1"}])
def test_incomplete_or_extra_inputs_are_not_silent_failures(shop, change):
    _change_json(shop / "baseline.json", **change)
    result = _check(shop)
    assert result.exit_code == 2 and "baseline" in result.output


@pytest.mark.parametrize(
    "suffix",
    [
        "database: shop.sqlite",
        "unknown: SECRET",
        "tasks: []",
        "broken: [SECRET",
    ],
)
def test_reject_invalid_yaml_without_echoing_private_fields(shop, suffix):
    path = shop / "suite.yaml"
    path.write_text(path.read_text() + suffix)
    result = _check(shop)
    assert result.exit_code == 2
    assert "SECRET" not in result.output and "SELECT" not in result.output


@pytest.mark.parametrize(
    "problem",
    [
        "escape",
        "missing",
        "duplicate",
        "bad_reference",
        "truncated_reference",
        "truncated_candidate",
    ],
)
def test_invalid_or_incomplete_suite_never_emits_a_verdict(shop, problem):
    path = shop / "suite.yaml"
    contents = yaml.safe_load(path.read_text())
    if problem == "escape":
        contents["database"] = "../fixture.sqlite"
        (shop / "shop.sqlite").rename(shop.parent / "fixture.sqlite")
    if problem == "missing":
        contents["database"] = "missing.sqlite"
    if problem == "duplicate":
        contents["tasks"].append(contents["tasks"][0])
    if problem == "bad_reference":
        contents["tasks"][0]["reference_sql"] = "SELECT unknown FROM orders"
    if problem.startswith("truncated"):
        contents["execution"]["row_limit"] = 1
        if problem == "truncated_candidate":
            _change_json(shop / "candidate.json", paid="SELECT customer FROM orders")
    path.write_text(yaml.safe_dump(contents))
    output = shop / "invalid.json"
    result = _check(shop, "--json", str(output))
    assert result.exit_code == 2 and not output.exists()
    if problem == "truncated_candidate":
        assert "Incomplete prediction" in result.output


def test_suite_identity_tracks_scoring_and_fixture_state(shop):
    initial = _report(shop)["suite_sha256"]
    path = shop / "suite.yaml"
    path.write_text(path.read_text().replace("policy: set", "policy: bag"))
    rescored = _report(shop)["suite_sha256"]
    assert rescored != initial
    with closing(sqlite3.connect(shop / "shop.sqlite")) as conn, conn:
        conn.execute("INSERT INTO orders VALUES(4,'Asha','paid',30)")
    assert _report(shop)["suite_sha256"] != rescored


def test_pending_wal_rejected(shop):
    (shop / "shop.sqlite-wal").write_bytes(b"pending")
    with pytest.raises(CheckError, match="static"):
        _report(shop)


def test_changing_snapshot_fails_closed(shop, monkeypatch):
    digests = iter(["a" * 64, "b" * 64])
    monkeypatch.setattr("schema_safe_bench.check._database_digest", lambda _: next(digests))
    with pytest.raises(CheckError, match="changed"):
        _report(shop)


def test_verify_report_destinations_before_creating_either_file(shop, tmp_path, monkeypatch):
    monkeypatch.setitem(
        sys.modules, "schema_safe_bench.reporting.html", SimpleNamespace(render_report=json.dumps)
    )
    first = tmp_path / "new"
    dangling = tmp_path / "dangling"
    dangling.symlink_to(tmp_path / "absent")
    for second in (first / "page.html", dangling, shop / "suite.yaml" / "report.html"):
        result = _check(shop, "--json", str(first), "--html", str(second))
        assert result.exit_code == 2
        assert not first.exists()


@pytest.mark.parametrize("path", ["2026-02-30", '"invalid\\0file"'])
def test_invalid_yaml_scalar_is_a_controlled_error(shop, path):
    suite = shop / "suite.yaml"
    suite.write_text(suite.read_text().replace("shop.sqlite", path))
    assert _check(shop).exit_code == 2


def test_invalid_database_is_a_controlled_error(shop):
    (shop / "shop.sqlite").write_bytes(b"incorrect file contents")
    assert _check(shop).exit_code == 2


def test_invalid_foreign_key_is_an_input_error_without_schema_text(shop):
    with closing(sqlite3.connect(shop / "shop.sqlite")) as conn:
        conn.executescript("""
            CREATE TABLE private_parent (a, b, PRIMARY KEY(a, b));
            CREATE TABLE private_child (a REFERENCES private_parent);
        """)
    result = _check(shop)
    assert result.exit_code == 2
    assert "catalog" in result.output
    assert "private_parent" not in result.output


def test_real_html_and_json_agree(shop, tmp_path):
    page, data = tmp_path / "report.html", tmp_path / "report.json"
    result = _check(shop, "--html", str(page), "--json", str(data))
    assert result.exit_code == 1
    report = json.loads(data.read_text())
    html = page.read_text()
    assert "1 regression despite a flat score" in html
    assert report["suite_sha256"] in html
    assert "SELECT SUM" not in html and "Asha" not in html


def test_sqlite_must_accept_the_actual_prediction(shop):
    _change_json(
        shop / "candidate.json", paid="SELECT SUM(amount), FROM orders WHERE status='paid'"
    )
    result = _check(shop)
    assert result.exit_code == 1
    assert "paid (bag)  match -> execution_error  regression" in result.output


def test_sqlite_must_accept_the_actual_reference(shop):
    path = shop / "suite.yaml"
    path.write_text(path.read_text().replace("SUM(amount) FROM", "SUM(amount), FROM"))
    assert _check(shop).exit_code == 2


def test_preserve_named_cte_columns_in_local_check(shop):
    query = "WITH t(v) AS (SELECT amount FROM orders WHERE status='paid') SELECT SUM(t.v) FROM t"
    _change_json(shop / "candidate.json", paid=query)
    assert _check(shop).exit_code == 0


def test_out_of_range_progress_interval_is_an_input_error(shop):
    path = shop / "suite.yaml"
    path.write_text(
        path.read_text().replace("progress_interval: 1000", "progress_interval: 9999999999")
    )
    assert _check(shop).exit_code == 2


@pytest.mark.parametrize(
    "query",
    [
        "WITH t(v) AS (SELECT amount FROM orders WHERE status='paid') SELECT SUM(v) FROM t",
        "WITH t AS (SELECT *, id AS n FROM orders) "
        "SELECT SUM(t.amount) FROM t WHERE t.status='paid'",
        "WITH t AS (SELECT o.*, id AS n FROM orders o) "
        "SELECT SUM(t.amount) FROM t WHERE t.status='paid'",
        "SELECT SUM(amount) FROM orders WHERE status='paid'; -- note",
        "SELECT SUM(amount) FROM orders WHERE status='paid'; /* note */",
    ],
)
def test_valid_sqlite_baseline_exposes_regression(shop, query):
    _change_json(shop / "baseline.json", paid=query)
    result = _check(shop)
    assert result.exit_code == 1
    assert "paid (bag)  match -> different  regression" in result.output


def test_trailing_comment_on_reference(shop):
    path = shop / "suite.yaml"
    suite = yaml.safe_load(path.read_text())
    suite["tasks"][0]["reference_sql"] += "; -- note"
    path.write_text(yaml.safe_dump(suite))
    assert _check(shop).exit_code == 1


@pytest.mark.parametrize(
    "query",
    [
        "SELECT 1; -- note\n SELECT 2",
        "SELECT 1; /* note */ DELETE FROM orders",
        "SELECT missing FROM orders; -- note",
        "SELECT amount FROM missing",
        "WITH t(v) AS (SELECT amount FROM orders) SELECT missing FROM t",
        "WITH t(v) AS (SELECT amount FROM orders) SELECT v FROM orders",
        "WITH t(v) AS (SELECT amount FROM orders) SELECT load_extension(v) FROM t",
        "WITH t(v) AS (SELECT amount FROM orders) SELECT v FROM missing",
        "WITH t AS (SELECT *, id AS n FROM orders) SELECT t.missing FROM t",
        "SELECT load_extension('blocked'); -- note",
    ],
)
def test_invalid_sql_stays_invalid(shop, query):
    _change_json(shop / "candidate.json", paid=query)
    result = _check(shop)
    assert result.exit_code == 1
    assert "paid (bag)  match -> invalid  regression" in result.output


def test_generated_columns_and_views_in_local_suite(shop):
    with closing(sqlite3.connect(shop / "shop.sqlite")) as conn:
        conn.executescript("""
            ALTER TABLE orders ADD COLUMN paid_amount INTEGER
                GENERATED ALWAYS AS (CASE WHEN status='paid' THEN amount END);
            CREATE VIEW revenue AS SELECT paid_amount AS value FROM orders;
            CREATE VIEW unrelated AS SELECT * FROM missing;
        """)
    _change_json(shop / "baseline.json", paid="SELECT SUM(paid_amount) FROM orders")
    _change_json(shop / "candidate.json", paid="SELECT SUM(value) FROM revenue")
    result = _check(shop)
    assert result.exit_code == 0
    assert "paid (bag)  match -> match" in result.output

    historical = extract_catalog(shop / "shop.sqlite")
    assert historical.table_names == {"orders"}
    assert "paid_amount" not in historical.columns_by_table()["orders"]


def test_research_validation_retains_historical_rejections(shop):
    validator = SqlValidator(extract_catalog(shop / "shop.sqlite"))
    assert not validator.validate("SELECT amount FROM orders; -- note").accepted
    assert not validator.validate(
        "WITH t(v) AS (SELECT amount FROM orders) SELECT SUM(v) FROM t"
    ).accepted


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        (
            "SELECT p.amount FROM orders p WHERE p.status='paid' "
            "UNION ALL SELECT p.credit FROM refunds p WHERE p.credit < 0",
            "match",
        ),
        (
            "SELECT p.amount FROM orders p WHERE p.status='paid' "
            "AND EXISTS (SELECT 1 FROM refunds p WHERE p.credit > 0)",
            "match",
        ),
        (
            "SELECT p.amount FROM orders p WHERE p.status='paid' "
            "UNION ALL SELECT p.credit FROM refunds p WHERE p.credit < 0 ORDER BY p.amount",
            "match",
        ),
        (
            "SELECT p.amount FROM orders p WHERE p.status='paid' AND EXISTS ("
            "SELECT 1 FROM refunds r WHERE r.credit > p.amount) "
            "UNION ALL SELECT p.credit FROM refunds p WHERE p.credit < 0",
            "match",
        ),
        (
            "SELECT p.amount FROM orders p WHERE EXISTS ("
            "SELECT 1 FROM refunds p WHERE p.status='paid')",
            "match",
        ),
        (
            "SELECT p.amount FROM orders p WHERE EXISTS ("
            "SELECT 1 FROM refunds p WHERE p.missing='paid')",
            "invalid",
        ),
        (
            "SELECT p.credit FROM orders p UNION ALL SELECT p.credit FROM refunds p",
            "invalid",
        ),
        (
            "SELECT p.credit FROM orders p WHERE EXISTS (SELECT 1 FROM refunds p)",
            "invalid",
        ),
    ],
)
def test_local_alias_resolution_follows_select_scope(shop, query, expected):
    with closing(sqlite3.connect(shop / "shop.sqlite")) as db:
        db.executescript("CREATE TABLE refunds(credit INTEGER); INSERT INTO refunds VALUES(90);")
    path = shop / "suite.yaml"
    suite = yaml.safe_load(path.read_text())
    suite["tasks"][0]["reference_sql"] = "SELECT amount FROM orders WHERE status='paid'"
    path.write_text(yaml.safe_dump(suite))
    _change_json(shop / "baseline.json", paid=query)
    result = _check(shop)
    assert result.exit_code == (1 if expected == "match" else 0)
    assert f"paid (bag)  {expected} -> different" in result.output
    if expected == "match":
        assert "Regressions: paid" in result.output
        assert not SqlValidator(extract_catalog(shop / "shop.sqlite")).validate(query).accepted


@pytest.mark.parametrize(
    ("filename", "contents", "diagnostic"),
    [
        ("suite.yaml", "tasks: " + "[" * 2000 + "SECRET" + "]" * 2000, "Invalid suite YAML"),
        ("candidate.json", '{"SECRET":' + "9" * 5000 + "}", "Invalid candidate JSON"),
        ("baseline.json", "[" * 5000 + '"SECRET"' + "]" * 5000, "baseline JSON"),
        ("baseline.json", '{"SECRET":"a","SECRET":"b"}', "Duplicate task ID in baseline"),
    ],
    ids=["yaml-depth", "large-number", "json-depth", "duplicate-id"],
)
def test_malformed_inputs_report_redacted_input_error(shop, filename, contents, diagnostic):
    (shop / filename).write_text(contents)
    output = shop / "result.json"
    result = _check(shop, "--json", str(output))
    assert result.exit_code == 2
    assert diagnostic in result.output
    assert "SECRET" not in result.output
    assert not output.exists()


@pytest.mark.parametrize("value", ["!!bool SECRET", "!!timestamp SECRET", '!!int ""', '!!float ""'])
def test_invalid_tagged_values_are_redacted(shop, value):
    (shop / "suite.yaml").write_text(f"suite_id: {value}")
    result = _check(shop)
    assert result.exit_code == 2
    assert "Invalid suite YAML" in result.output
    assert "SECRET" not in result.output
