from pathlib import Path

import pytest

from schema_safe_bench.reporting import compare_paired_runs, load_traces, write_run_comparison

ROOT = Path(__file__).resolve().parents[1]
B0_TRACES = ROOT / "results" / "b0-openai-gpt-5-6-luna-smoke" / "trace.jsonl"


def test_identical_trace_sets_produce_zero_delta(tmp_path: Path) -> None:
    traces = load_traces(B0_TRACES)
    comparison = compare_paired_runs(traces, traces)

    assert comparison.baseline.correct == comparison.treatment.correct == 6
    assert comparison.deltas == {
        "correct": 0,
        "accuracy": 0.0,
        "abstained": 0,
        "invalid": 0,
        "execution_errors": 0,
        "schema_chars": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "estimated_cost_usd": 0.0,
    }
    assert comparison.context_truncated_tasks == 0
    assert not comparison.improved_task_ids
    assert not comparison.regressed_task_ids
    assert len(comparison.unchanged_task_ids) == 20

    output = tmp_path / "comparison.json"
    assert write_run_comparison(comparison, output) == output
    with pytest.raises(FileExistsError, match="already exists"):
        write_run_comparison(comparison, output)


def test_paired_comparison_rejects_different_task_sets() -> None:
    traces = load_traces(B0_TRACES)
    with pytest.raises(ValueError, match="identical task IDs"):
        compare_paired_runs(traces, traces[:-1])


@pytest.mark.parametrize("method", ["b3", "b5"])
def test_interrupted_legacy_references_have_no_verdict(method: str) -> None:
    path = ROOT / "results" / f"{method}-openai-gpt-5-6-luna-smoke" / "trace.jsonl"
    rows = load_traces(path)
    old = next(trace for trace in rows if trace.task_id == "637")
    assert old.failure_label == "semantic_mismatch"
    assert old.comparison and not old.comparison.comparable
    comparison = compare_paired_runs(rows, rows)
    item = next(case for case in comparison.paired_outcomes if case.task_id == "637")
    assert item.baseline_outcome == "comparison_unavailable"
    assert comparison.baseline.failure_categories["comparison_unavailable"] == 1
    assert item.correctness_change == "unavailable"
    assert comparison.unavailable_task_ids == ["637"]


@pytest.mark.parametrize("field", ["question", "db_id"])
def test_matching_ids_cannot_mask_changed_questions_or_databases(field: str) -> None:
    rows = load_traces(B0_TRACES)
    changed = rows[0].model_copy(update={field: "different"})
    with pytest.raises(ValueError, match="database or question differs"):
        compare_paired_runs(rows, [changed, *rows[1:]])


def test_paired_inputs_reject_duplicate_ids_and_inconsistent_policies() -> None:
    rows = load_traces(B0_TRACES)
    with pytest.raises(ValueError, match="unique task IDs"):
        compare_paired_runs(rows, [*rows, rows[-1]])
    other = rows[0].model_copy(deep=True)
    assert other.comparison
    other.comparison.policy = "strict-v1"
    with pytest.raises(ValueError, match="comparison policy"):
        compare_paired_runs(rows, [other, *rows[1:]])


def test_cli_rejects_changed_trace_bytes_and_wrong_task_membership(tmp_path: Path) -> None:
    import json

    from typer.testing import CliRunner

    from schema_safe_bench.cli import app

    evidence = ROOT / "results/schema-evidence-smoke/b0.json"
    trace = tmp_path / "trace.jsonl"
    evidence_copy = tmp_path / "evidence.json"
    evidence_copy.write_bytes(evidence.read_bytes())
    trace.write_bytes(B0_TRACES.read_bytes() + b"\n")
    out = tmp_path / "report.json"
    args = [
        "results",
        "compare",
        "--baseline",
        str(B0_TRACES),
        "--treatment",
        str(trace),
        "--baseline-evidence",
        str(evidence),
        "--treatment-evidence",
        str(evidence_copy),
        "--output",
        str(out),
    ]
    runner = CliRunner()
    result = runner.invoke(app, args)
    assert result.exit_code == 2 and "source digest" in result.output
    assert not out.exists()
    trace.write_bytes(B0_TRACES.read_bytes())
    payload = json.loads(evidence.read_bytes())
    payload["tasks"][0]["db_id"] = "wrong"
    evidence_copy.write_text(json.dumps(payload))
    result = runner.invoke(app, args)
    assert result.exit_code == 2 and "does not match" in result.output
    assert not out.exists()
    evidence_copy.write_bytes(evidence.read_bytes())
    result = runner.invoke(app, args)
    assert result.exit_code == 0
    assert json.loads(out.read_text())["deltas"]["correct"] == 0
