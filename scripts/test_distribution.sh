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

# Prove that the same aggregate score can conceal a lost match. Run from the
# installed wheel without a checkout, model configuration or the original assets.
unset OPENAI_API_KEY
schema-safe-bench demo
schema-safe-bench init --example shop
check=(schema-safe-bench check --suite shop/suite.yaml --baseline shop/baseline.json)
"${check[@]}" --candidate shop/baseline.json
status=0
"${check[@]}" --candidate shop/candidate.json --json changes.json --html changes.html || status=$?
test "$status" -eq 1
python - <<'PY'
import json
from pathlib import Path

data = json.loads(Path("changes.json").read_text())
assert data["baseline_correct"] == data["candidate_correct"] == 3
assert data["regressions"] == ["paid"] and data["improvements"] == ["refund"]
assert data["suite_sha256"] in Path("changes.html").read_text()
PY
status=0
"${check[@]}" --candidate missing.json || status=$?
test "$status" -eq 2
