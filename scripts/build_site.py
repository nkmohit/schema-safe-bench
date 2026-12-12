"""Build an explicit set of public pages, using only synthetic fixture data."""

import argparse
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo

from build_studio_preview import build_preview

from schema_safe_bench.check import check_suite
from schema_safe_bench.retail import create_retail
from schema_safe_bench.studio.offline import offline_page

ROOT = Path(__file__).resolve().parents[1]
STATIC = ("index.html", "demo.js", "styles.css", "favicon.svg")
FRAMEWORK_FILES = ("README.md", "adapters.py", "demo.py", "requirements.txt")


def build_site(output: Path) -> None:
    output.mkdir(parents=True, exist_ok=False)
    for name in STATIC:
        shutil.copyfile(ROOT / "site" / name, output / name)
    shutil.copyfile(ROOT / "tools/task-worksheet.html", output / "worksheet.html")
    build_preview(output / "studio.html")

    with TemporaryDirectory() as tmp:
        retail = Path(tmp) / "retail"
        create_retail(retail)
        report = check_suite(
            retail / "suite.yaml", retail / "baseline.json", retail / "candidate.json"
        )
    outcomes = {item["snapshot_id"]: item["report"]["regressions"] for item in report["snapshots"]}
    if outcomes != {"single": [], "split": ["tea-shipping"]}:
        raise ValueError("Retail fixture no longer reproduces the published example")
    (output / "retail.html").write_text(offline_page(report, mode="comparison"), encoding="utf-8")

    with ZipFile(output / "frameworks.zip", "x") as bundle:
        for name in (*FRAMEWORK_FILES, "LICENSE"):
            directory = ROOT if name == "LICENSE" else ROOT / "examples/frameworks"
            info = ZipInfo(name)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            bundle.writestr(info, (directory / name).read_bytes())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New directory for the public site")
    build_site(parser.parse_args().output)
