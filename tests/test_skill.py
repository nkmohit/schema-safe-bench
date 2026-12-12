"""Exercise the distributed skill's commands outside the project, without downloads."""

import json
import re
import shlex
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

import yaml
from typer.testing import CliRunner

from schema_safe_bench.cli import app

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/sql-regression-check"


def test_skill_archive_is_reproducible_and_contains_only_portable_text(tmp_path):
    def build(path):
        return subprocess.run(
            [sys.executable, str(ROOT / "scripts/package_skill.py"), str(path)],
            cwd=tmp_path,
            capture_output=True,
        )

    archive = tmp_path / "release.zip"
    other = tmp_path / "repeat.zip"
    assert build(archive).returncode == build(other).returncode == 0
    assert archive.read_bytes() == other.read_bytes()
    assert build(archive).returncode != 0
    assert archive.read_bytes() == other.read_bytes()
    with ZipFile(archive) as bundle:
        assert sorted(bundle.namelist()) == ["LICENSE", "SKILL.md", "agents/openai.yaml"]
        for name in bundle.namelist():
            source = ROOT if name == "LICENSE" else SKILL
            assert bundle.read(name).decode("utf-8") == (source / name).read_text(encoding="utf-8")
        _, header, _ = bundle.read("SKILL.md").decode().split("---", 2)
        metadata = yaml.safe_load(header)
        assert metadata["name"] == SKILL.name and metadata["description"]
        ui = yaml.safe_load(bundle.read("agents/openai.yaml"))
        assert f"${SKILL.name}" in ui["interface"]["default_prompt"]


def test_skill_commands_detect_a_lost_match_and_a_fix(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    commands = {}
    for block in re.findall(r"```bash\n(.*?)\n```", (SKILL / "SKILL.md").read_text(), re.S):
        args = shlex.split(block.replace("\\\n", ""))
        if args[0] == "schema-safe-bench":
            example = "retail" if "retail" in args or "retail/suite.yaml" in args else "shop"
            commands[example, args[1]] = args[1:]

    runner = CliRunner()
    assert runner.invoke(app, commands["shop", "demo"]).exit_code == 0
    assert runner.invoke(app, commands["shop", "init"]).exit_code == 0
    check = commands["shop", "check"]
    assert runner.invoke(app, check).exit_code == 1
    data = json.loads(Path("report.json").read_text())
    assert data["regressions"] == ["paid"]
    assert data["improvements"] == ["refund"]
    assert data["baseline_correct"] == data["candidate_correct"] == 3
    assert Path("report.html").is_file()
    assert "paid" in Path("report.md").read_text()

    candidate = Path("shop/candidate.json")
    revised = json.loads(candidate.read_text())
    revised["paid"] = "SELECT SUM(amount) FROM orders WHERE status = 'paid'"
    candidate.write_text(json.dumps(revised))
    # Reusing the same report paths must be treated as an incomplete check.
    assert runner.invoke(app, check).exit_code == 2
    fresh = [arg.replace("report.", "fixed.") for arg in check]
    assert runner.invoke(app, fresh).exit_code == 0
    assert json.loads(Path("fixed.json").read_text())["regressions"] == []

    assert "paid" not in Path("fixed.md").read_text()

    assert runner.invoke(app, commands["retail", "init"]).exit_code == 0
    assert runner.invoke(app, commands["retail", "check"]).exit_code == 1
    snapshots = json.loads(Path("retail.json").read_text())["snapshots"]
    assert {s["snapshot_id"]: s["report"]["regressions"] for s in snapshots} == {
        "single": [],
        "split": ["tea-shipping"],
    }
    assert "tea-shipping" in Path("retail.md").read_text()
