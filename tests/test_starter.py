"""Keep the distributed starter in sync with the onboarding documentation."""

import json
import re
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

from typer.testing import CliRunner

from schema_safe_bench.cli import app

ROOT = Path(__file__).resolve().parents[1]


def test_packaged_starter(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    package = [sys.executable, str(ROOT / "scripts/package_starter.py")]
    subprocess.run([*package, "starter.zip"], check=True)
    subprocess.run([*package, "again.zip"], check=True)
    assert Path("starter.zip").read_bytes() == Path("again.zip").read_bytes()
    with ZipFile("starter.zip") as archive:
        assert sorted(archive.namelist()) == ["LICENSE", "README.md", "capture.py", "tasks.csv"]
        archive.extractall()
    runner = CliRunner()
    assert runner.invoke(app, ["init", "--example", "shop"]).exit_code == 0
    build = [
        "suite",
        "create",
        "--database",
        "shop/shop.sqlite",
        "--tasks",
        "tasks.csv",
        "--output",
        "evaluation",
        "--reviewed",
    ]
    assert runner.invoke(app, build).exit_code == 0
    (sample,) = re.findall(r"<<'PYTHON'\n(.*?)\nPYTHON", Path("README.md").read_text(), re.S)
    monkeypatch.chdir("evaluation")
    subprocess.run([sys.executable, "../capture.py"], check=True)
    check = ["check", "--suite", "suite.yaml", "--baseline", "before.json", "--candidate"]
    assert runner.invoke(app, [*check, "after.json", "--json", "result.json"]).exit_code == 1
    assert json.loads(Path("result.json").read_text())["regressions"] == ["paid"]
    subprocess.run([sys.executable, "-c", sample], check=True)
    assert runner.invoke(app, [*check, "fixed.json"]).exit_code == 0
