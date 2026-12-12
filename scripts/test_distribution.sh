#!/usr/bin/env bash
# Exercise the package from an empty directory, independently of the source tree.
set -euo pipefail
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
uv build --out-dir "$work/dist"
uv venv --python 3.12 "$work/env"
uv pip install --python "$work/env/bin/python" "$work"/dist/*.whl
unset PYTHONPATH
cd "$work"
export PATH="$work/env/bin:$PATH"
schema-safe-bench doctor
schema-safe-bench --help
schema-safe-bench results compare --help
python - <<'PY'
from importlib.metadata import version
from schema_safe_bench import __version__

assert version("schema-safe-bench") == __version__
PY
