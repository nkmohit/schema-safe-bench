"""Build the paid orders walkthrough from the same examples readers run."""

import argparse
import re
from pathlib import Path
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]


def example(guide: str, language: str) -> str:
    source = (ROOT / "docs" / guide).read_text(encoding="utf-8")
    (block,) = re.findall(rf"```{language}\n(.*?)\n```", source, re.S)
    return block + "\n"


def package_starter(output: Path) -> None:
    contents = {
        "README.md": (ROOT / "examples/paid-orders/README.md").read_text(encoding="utf-8"),
        "LICENSE": (ROOT / "LICENSE").read_text(encoding="utf-8"),
        "tasks.csv": example("build-a-suite.md", "csv"),
        "capture.py": example("prediction-capture.md", "python"),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(output, "x") as archive:
        for name, content in contents.items():
            entry = ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, content)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    package_starter(parser.parse_args().output)
