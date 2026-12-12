"""Generate both shopping snapshots with the same builder used by the installed CLI."""

import argparse
from pathlib import Path

from schema_safe_bench.retail import create_retail as build

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New directory for the example snapshots")
    args = parser.parse_args()
    build(args.output)
