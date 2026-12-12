"""The same predictions pass the simple fixture and fail on a split order line."""

import json
import subprocess
import sys
from pathlib import Path

from typer.testing import CliRunner

from schema_safe_bench.cli import app

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "retail"


def test_shipping_fee_regression_across_fixtures(tmp_path):
    fixtures = tmp_path / "fixtures"
    subprocess.run([sys.executable, EXAMPLE / "build.py", fixtures], check=True)
    fingerprints = set()
    for name, expected_exit in (("single", 0), ("split", 1)):
        report = tmp_path / f"{name}.json"
        result = CliRunner().invoke(
            app,
            [
                "check",
                "--suite",
                str(fixtures / name / "suite.yaml"),
                "--baseline",
                str(EXAMPLE / "baseline.json"),
                "--candidate",
                str(EXAMPLE / "candidate.json"),
                "--json",
                str(report),
            ],
        )
        assert result.exit_code == expected_exit, result.output
        data = json.loads(report.read_text())
        fingerprints.add(data["suite_sha256"])
        assert data["baseline_correct"] == 1
        assert data["cases"][0]["candidate"] == ("match" if name == "single" else "different")
        assert data["regressions"] == ([] if name == "single" else ["tea-shipping"])
    assert len(fingerprints) == 2
