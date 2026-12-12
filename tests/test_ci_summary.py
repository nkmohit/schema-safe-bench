"""Exercise Markdown CI evidence, privacy, and output safety on a controlled local suite."""

import json
import sqlite3
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from schema_safe_bench import __version__
from schema_safe_bench.check import check_suite
from schema_safe_bench.cli import app
from schema_safe_bench.shop import create_shop


@pytest.fixture
def shop(tmp_path):
    root = tmp_path / "shop"
    create_shop(root)
    return root


def _check(shop: Path, *options):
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
            *map(str, options),
        ],
    )


def test_summary_on_flat_score_preserves_other_formats_and_exit(shop, tmp_path):
    summary = tmp_path / "reports" / "summary.md"
    comparison = tmp_path / "comparison.json"
    html = tmp_path / "report.html"
    result = _check(shop, "--summary", summary, "--json", comparison, "--html", html)
    assert result.exit_code == 1
    data = json.loads(comparison.read_text())
    assert data == check_suite(shop / "suite.yaml", shop / "baseline.json", shop / "candidate.json")
    assert data["format_version"] == "1" and data["suite_sha256"] in html.read_text()
    body = summary.read_text()
    assert "| Baseline | 3/5 | 2 |" in body
    assert "| Candidate | 3/5 | 2 |" in body
    assert "**Regressions (1)** `paid`" in body
    assert "**Improvements (1)** `refund`" in body
    for value in ("shop", data["suite_sha256"], __version__, sqlite3.sqlite_version):
        assert f"`{value}`" in body
    for private in ("SELECT", "How much", "Asha", "shop.sqlite", str(shop)):
        assert private not in body

    other = tmp_path / "other.md"
    assert _check(shop, "--fail-on", "never", "--summary", other).exit_code == 0
    assert other.read_bytes() == summary.read_bytes()


def test_zero_baseline_warns_without_changing_the_gate(shop, tmp_path):
    baseline = shop / "baseline.json"
    baseline.write_text(json.dumps(dict.fromkeys(json.loads(baseline.read_text()), "ABSTAIN")))
    summary = tmp_path / "summary.md"
    result = _check(shop, "--summary", summary)
    assert result.exit_code == 0
    assert "No baseline matches" in result.output
    assert "No baseline matches" in _check(shop).output
    assert "No baseline matches" in summary.read_text()
    assert "| Baseline | 0/5 | 5 |" in summary.read_text()
    assert "**Regressions (0)**" in summary.read_text()


def test_summary_keeps_markdown_ids_literal_and_bounds_the_list(shop, tmp_path):
    suite_path = shop / "suite.yaml"
    suite = yaml.safe_load(suite_path.read_text())
    suite["suite_id"] = "__retail__"
    task = suite["tasks"][0]
    ids = [f"__tea-{index}__" for index in range(23)]
    suite["tasks"] = [task | {"task_id": key} for key in ids]
    suite_path.write_text(yaml.safe_dump(suite))
    (shop / "baseline.json").write_text(json.dumps(dict.fromkeys(ids, task["reference_sql"])))
    (shop / "candidate.json").write_text(json.dumps(dict.fromkeys(ids, "ABSTAIN")))
    summary = tmp_path / "summary.md"
    assert _check(shop, "--summary", summary).exit_code == 1
    body = summary.read_text()
    assert "`__retail__`" in body
    assert "`__tea-0__`" in body and "`__tea-19__`" in body
    assert "**Regressions (23)**" in body
    assert "__tea-20__" not in body and "3 more" in body


@pytest.mark.parametrize("bad", ["input", "reference", "id"])
def test_incomplete_input_never_creates_a_summary(shop, tmp_path, bad):
    if bad == "input":
        (shop / "candidate.json").write_text("{}")
    else:
        path = shop / "suite.yaml"
        suite = yaml.safe_load(path.read_text())
        if bad == "reference":
            suite["tasks"][0]["reference_sql"] = "SELECT PRIVATE_MARKER FROM orders"
        else:
            suite["suite_id"] = "bad\n### PRIVATE_MARKER"
        path.write_text(yaml.safe_dump(suite))
    summary = tmp_path / "summary.md"
    result = _check(shop, "--summary", summary, "--fail-on", "never")
    assert result.exit_code == 2 and "PRIVATE_MARKER" not in result.output
    assert not summary.exists()


@pytest.mark.parametrize("kind", ["same", "nested", "existing", "dangling", "link", "alias"])
def test_verify_all_destinations_before_writing_summary(shop, tmp_path, kind):
    comparison = tmp_path / "report.json"
    html = tmp_path / "report.html"
    summary = tmp_path / "summary.md"
    if kind == "same":
        summary = comparison
    elif kind == "nested":
        summary = html / "child.md"
    elif kind == "existing":
        summary.write_text("retain")
    elif kind == "dangling":
        summary.symlink_to(tmp_path / "missing")
    elif kind == "link":
        summary.symlink_to(shop / "suite.yaml")
    else:
        directory = tmp_path / "linked-directory"
        directory.symlink_to(tmp_path, target_is_directory=True)
        summary = directory / html.name
    original = (shop / "suite.yaml").read_bytes()
    result = _check(shop, "--json", comparison, "--html", html, "--summary", summary)
    assert result.exit_code == 2
    assert not comparison.exists() and not html.exists()
    assert (shop / "suite.yaml").read_bytes() == original
    if kind == "existing":
        assert summary.read_text() == "retain"
    assert not (tmp_path / "missing").exists()


def test_late_destination_collision_does_not_publish_partial_reports(shop, tmp_path, monkeypatch):
    comparison = tmp_path / "out.json"
    html = tmp_path / "out.html"
    summary = tmp_path / "out.md"
    original = Path.open

    def collide(path, *args, **kwargs):
        if path == summary.resolve() and args[:1] == ("x",):
            # Simulate the path becoming occupied after the preflight.
            with original(path, "x") as stream:
                stream.write("keep this report")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", collide)
    result = _check(shop, "--json", comparison, "--html", html, "--summary", summary)
    assert result.exit_code == 2
    assert summary.read_text() == "keep this report"
    assert not comparison.exists() and not html.exists()
    assert "Wrote " not in result.output


def test_report_message_points_to_readable_path(shop, tmp_path):
    html = tmp_path / "out.html"
    summary = tmp_path / "summary.md"
    result = _check(shop, "--html", html, "--summary", html / ".." / summary.name)
    assert result.exit_code == 1
    assert f"Wrote {summary.resolve()}" in result.output
    assert summary.is_file()
