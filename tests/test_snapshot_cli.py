"""A regression on any snapshot must be visible even when another snapshot is incomplete."""

import json
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from schema_safe_bench.cli import app


@pytest.fixture
def retail(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    init = ["init", "--example", "retail"]
    result = CliRunner().invoke(app, init)
    assert result.exit_code == 0, result.output
    directory = Path("retail")
    assert directory.joinpath("suite.yaml").is_file()
    assert CliRunner().invoke(app, init).exit_code == 2
    return directory


def run_check(directory, *extra):
    return CliRunner().invoke(
        app,
        [
            "check",
            "--suite",
            str(directory / "suite.yaml"),
            "--baseline",
            str(directory / "baseline.json"),
            "--candidate",
            str(directory / "candidate.json"),
            "--json",
            "results.json",
            "--html",
            "results.html",
            "--summary",
            "summary.md",
            *extra,
        ],
    )


@pytest.mark.parametrize("reverse", [True, False])
@pytest.mark.parametrize("ignore", [True, False])
def test_check_reports_both_snapshots(retail, reverse, ignore):
    path = retail / "suite.yaml"
    spec = yaml.safe_load(path.read_text())
    if reverse:
        spec["snapshots"] = dict(reversed(spec["snapshots"].items()))
        path.write_text(yaml.safe_dump(spec, sort_keys=False))
    result = run_check(retail, "--fail-on", "never" if ignore else "regression")
    assert result.exit_code == (0 if ignore else 1), result.output
    report = json.loads(Path("results.json").read_text())
    assert report["format_version"] == "2"
    snapshots = {item["snapshot_id"]: item["report"] for item in report["snapshots"]}
    assert list(snapshots) == list(spec["snapshots"])
    assert snapshots["single"]["regressions"] == []
    assert snapshots["split"]["regressions"] == ["tea-shipping"]
    assert snapshots["single"]["suite_sha256"] != snapshots["split"]["suite_sha256"]
    html = Path("results.html").read_text()
    assert "connect-src 'none'" in html
    assert json.loads(html.split('id="comparison">', 1)[1].split("</script>", 1)[0]) == report
    for output in (result.output, Path("summary.md").read_text(), html, json.dumps(report)):
        assert "tea-shipping" in output and "single" in output and "split" in output
        for private in ("shipping_cents", "orders.sqlite", "How many cents", "'TEA'"):
            assert private not in output


@pytest.mark.parametrize("ignore", [False, True])
def test_incomplete_check_keeps_evidence_and_exits_two(retail, ignore):
    (retail / "single/orders.sqlite").unlink()
    result = run_check(retail, "--fail-on", "never" if ignore else "regression")
    assert result.exit_code == 2
    first, second = json.loads(Path("results.json").read_text())["snapshots"]
    assert "error" in first and "report" not in first
    assert second["report"]["regressions"] == ["tea-shipping"]
    for text in (result.output, Path("summary.md").read_text()):
        assert "incomplete" in text.lower()
        assert "tea-shipping" in text and "single" in text and "split" in text


def test_corrected_candidate(retail):
    (retail / "candidate.json").write_text((retail / "baseline.json").read_text())
    result = run_check(retail)
    assert result.exit_code == 0
    assert "**2 snapshots · 0 incomplete · 0 lost matches**" in Path("summary.md").read_text()
    for item in json.loads(Path("results.json").read_text())["snapshots"]:
        assert item["report"]["candidate_correct"] == item["report"]["baseline_correct"] == 1


def test_single_snapshot_summary(retail):
    path = retail / "suite.yaml"
    spec = yaml.safe_load(path.read_text())
    del spec["snapshots"]["single"]
    path.write_text(yaml.safe_dump(spec))
    assert run_check(retail).exit_code == 1
    assert "**1 snapshot · 0 incomplete · 1 lost match**" in Path("summary.md").read_text()


def test_baseline_gap(retail):
    original = (retail / "baseline.json").read_text()
    (retail / "candidate.json").write_text(original)
    (retail / "baseline.json").write_text('{"tea-shipping":"ABSTAIN"}')
    result = run_check(retail)
    assert result.exit_code == 0
    assert (
        "zero" in Path("summary.md").read_text().lower()
        or "no baseline" in Path("summary.md").read_text().lower()
    )
    assert all(
        not item["report"]["regressions"]
        for item in json.loads(Path("results.json").read_text())["snapshots"]
    )


def test_retail_starter_agrees_with_checked_in_example(retail):
    example = Path(__file__).resolve().parents[1] / "examples/retail"
    for name in ("candidate.json", "baseline.json"):
        assert json.loads((retail / name).read_text()) == json.loads((example / name).read_text())
    assert yaml.safe_load((retail / "single/suite.yaml").read_text()) == yaml.safe_load(
        (example / "suite.yaml").read_text()
    )


def test_binary_yaml_key_cannot_replace_a_failing_snapshot(retail):
    path = retail / "suite.yaml"
    spec = yaml.safe_load(path.read_text())
    # YAML binary and text keys are distinct until a string coercion merges them.
    spec["snapshots"] = {"split": "split/orders.sqlite", b"split": "single/orders.sqlite"}
    path.write_text(yaml.safe_dump(spec, sort_keys=False))
    result = run_check(retail)
    assert result.exit_code == 2
    assert "Invalid suite field: snapshots" in result.output
    assert not Path("results.json").exists()


def test_malformed_cte_does_not_block_other_snapshots(retail):
    query = "WITH private_cte AS (orders) SELECT * FROM private_cte"
    (retail / "candidate.json").write_text(json.dumps({"tea-shipping": query}))
    result = run_check(retail)
    assert result.exit_code == 1 and "private_cte" not in result.output
    snapshots = json.loads(Path("results.json").read_text())["snapshots"]
    assert len(snapshots) == 2
    for item in snapshots:
        assert item["report"]["regressions"] == ["tea-shipping"]
        assert item["report"]["cases"][0]["candidate"] == "invalid"
