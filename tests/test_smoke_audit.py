import json
import runpy
from pathlib import Path

import pytest

from schema_safe_bench.evaluation import load_schema_evidence_report

ROOT = Path(__file__).resolve().parents[1]
AUDIT = runpy.run_path(str(ROOT / "scripts/audit_smoke.py"))


def test_offline_audit_explains_historical_results(capsys, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    AUDIT["main"](["--json"])
    output = capsys.readouterr().out
    report = json.loads(output)
    assert "SELECT " not in output
    assert "rows" not in output
    assert report["first_pass"] == {
        "records": 120,
        "unique_digests": 98,
        "repeated_digests": 8,
        "different_sql": ["218", "244", "414"],
    }
    assert report["tasks_per_method"] == 20
    methods = report["methods"]
    assert sum(len(m["unresolved_joins"]) for m in methods.values()) == 16
    assert all(m["unavailable_references"] == ["116", "637"] for m in methods.values())
    assert methods["B3"]["unavailable_mismatches"] == ["637"]
    assert methods["B5"]["unavailable_mismatches"] == ["637"]
    assert methods["B0"]["bag_disagreements"] == ["24"]
    assert methods["B3"]["bag_disagreements"] == ["414"]
    assert methods["B6"]["validation_drift"] == {"116": "invalid -> valid"}
    assert sum(len(m["validation_drift"]) for m in methods.values()) == 5
    sweep = {row["k"]: row for row in report["bm25"]}
    assert sweep[12] == {"k": 12, "complete": 8, "characters": 15827}
    assert sweep[24] == {"k": 24, "complete": 14, "characters": 22572}
    assert sweep[64]["complete"] == 19
    assert "20/20" in AUDIT["summary"](report)


def test_control_detects_changed_schema_without_echoing_it():
    rows = AUDIT["load_runs"](ROOT)
    rows["B2"][0].schema_pack.serialized = "sensitive marker"
    evidence = load_schema_evidence_report(ROOT / "results/schema-evidence-smoke/b0.json")
    with pytest.raises(ValueError, match="control") as error:
        AUDIT["sweep"](rows["B0"], rows["B2"], {t.task_id: t.evidence for t in evidence.tasks})
    assert "sensitive marker" not in str(error.value)


def test_edited_trace_stops_the_audit_before_parsing(tmp_path):
    for name in (
        "data/processed/manifests/bird-minidev-select-smoke.json",
        "results/schema-evidence-smoke/b0.json",
    ):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((ROOT / name).read_bytes())
    edited = AUDIT["trace_path"](tmp_path, "B0")
    edited.parent.mkdir()
    edited.write_text("bad trace")
    with pytest.raises(ValueError, match="trace digest"):
        AUDIT["load_runs"](tmp_path)
