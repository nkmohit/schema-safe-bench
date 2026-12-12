"""Create one offline Studio page with two recorded, synthetic shop outcomes."""

import argparse
import json
from importlib.resources import files
from pathlib import Path
from tempfile import TemporaryDirectory

from schema_safe_bench.check import check_suite
from schema_safe_bench.shop import create_shop
from schema_safe_bench.studio.server import build_state


def build_preview(output: Path) -> None:
    with TemporaryDirectory() as tmp:
        shop = Path(tmp) / "shop"
        create_shop(shop)
        suite = shop / "suite.yaml"
        baseline = shop / "baseline.json"
        candidate = shop / "candidate.json"
        original = build_state(suite, baseline, candidate, demo=True)
        fixed = dict(original["candidate"], paid=original["baseline"]["paid"])
        candidate.write_text(json.dumps(fixed), encoding="utf-8")
        samples = {"original": original, "fixed": check_suite(suite, baseline, candidate)}
    template = files("schema_safe_bench.studio").joinpath("index.html").read_text(encoding="utf-8")
    payload = json.dumps(samples, separators=(",", ":")).replace("<", "\\u003c")
    block = f'<script type="application/json" id="samples">{payload}</script>'
    if template.count("<!-- samples -->") != 1:
        raise ValueError("Missing preview insertion point")
    page = template.replace("<!-- samples -->", block).replace(
        "connect-src 'self'", "connect-src 'none'"
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as stream:
        stream.write(page)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    build_preview(parser.parse_args().output)
