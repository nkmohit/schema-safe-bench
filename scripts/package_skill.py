"""Build a reproducible, text-only SQL regression skill from an explicit file list."""

import argparse
from pathlib import Path
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/sql-regression-check"


def package_skill(output: Path) -> None:
    files = {
        "SKILL.md": SKILL / "SKILL.md",
        "agents/openai.yaml": SKILL / "agents/openai.yaml",
        "LICENSE": ROOT / "LICENSE",
    }
    contents = {name: source.read_text(encoding="utf-8") for name, source in files.items()}
    output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(output, mode="x") as archive:
        for name, content in contents.items():
            # Fixed metadata keeps host permissions and timestamps out of the archive.
            entry = ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, content)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="A new ZIP file to create")
    args = parser.parse_args()
    try:
        package_skill(args.output)
    except OSError as exc:
        parser.error(str(exc))
    print(f"Wrote {args.output}")
