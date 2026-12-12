#!/usr/bin/env bash
# Exercise the package from an empty directory, independently of the source tree.
set -euo pipefail
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
uv build --out-dir "$work/dist"
# Enforce the publication boundary on the built artifacts, including untracked files.
python3 - "$work/dist" <<'PY'
import sys
import tarfile
import zipfile
from pathlib import Path, PurePosixPath

dist = Path(sys.argv[1])
metadata = {".gitignore", "CITATION.cff", "CHANGELOG.md", "LICENSE", "README.md",
            "pyproject.toml", "PKG-INFO"}
assets = {"schema_safe_bench/studio/index.html", "schema_safe_bench/py.typed"}
expected = {"src/" + name for name in assets}
with tarfile.open(next(dist.glob("*.tar.gz"))) as src:
    names = {"/".join(PurePosixPath(name).parts[1:]) for name in src.getnames()}
    assert expected <= names
    for member in src:
        if member.isdir():
            continue
        path = PurePosixPath(*PurePosixPath(member.name).parts[1:])
        source = path.is_relative_to("src/schema_safe_bench") and path.suffix == ".py"
        assert member.isfile() and (source or str(path) in metadata or str(path) in expected), member.name
with zipfile.ZipFile(next(dist.glob("*.whl"))) as wheel:
    assert assets <= set(wheel.namelist())
    for name in wheel.namelist():
        path = PurePosixPath(name)
        source = path.is_relative_to("schema_safe_bench") and path.suffix == ".py"
        assert source or name in assets or path.parts[0].endswith(".dist-info"), name
PY
uv venv --python 3.12 "$work/env"
uv pip install --python "$work/env/bin/python" "$work"/dist/*.whl
unset PYTHONPATH
cd "$work"
export PATH="$work/env/bin:$PATH"
schema-safe-bench doctor
schema-safe-bench studio --help
python -c 'from schema_safe_bench.studio.server import _page; assert b"SchemaSafeBench Studio" in _page()'
COLUMNS=100 schema-safe-bench --help | grep -F "Offline regression testing for AI-generated SQL on SQLite."
schema-safe-bench results compare --help
cli_version=$(schema-safe-bench --version)
python - "$cli_version" <<'PY'
import sys
from importlib.metadata import version
from schema_safe_bench import __version__

assert version("schema-safe-bench") == __version__
assert sys.argv[1] == f"SchemaSafeBench {__version__}"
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

# Check the installed starter, offline inspector and CI summary together.
schema-safe-bench init --example retail
status=0
schema-safe-bench check --suite retail/suite.yaml --baseline retail/baseline.json \
  --candidate retail/candidate.json --json retail.json --html retail.html \
  --summary retail.md || status=$?
test "$status" -eq 1
python - <<'PY'
import json
from pathlib import Path

report = json.loads(Path("retail.json").read_text())
assert report["format_version"] == "2"
assert {item["snapshot_id"]: item["report"]["regressions"] for item in report["snapshots"]} == {
    "single": [], "split": ["tea-shipping"]
}
html = Path("retail.html").read_text()
summary = Path("retail.md").read_text()
assert 'id="comparison">' in html and "connect-src 'none'" in html
assert "**2 snapshots · 0 incomplete · 1 lost match**" in summary
for output in (html, summary, json.dumps(report)):
    assert "tea-shipping" in output and "shipping_cents" not in output
PY

# Verify a fresh local suite using only the installed CLI.
schema-safe-bench suite template --output tasks.csv
cat >> tasks.csv <<'CSV'
paid,What is the total amount of paid orders?,bag,SELECT SUM(amount) FROM orders WHERE status = 'paid',SELECT SUM(amount) FROM orders
CSV
schema-safe-bench suite create --database shop/shop.sqlite --tasks tasks.csv --output evaluation --reviewed
python - <<'PY'
import json
from pathlib import Path

assert json.loads(Path("evaluation/questions.json").read_text()) == {
    "paid": "What is the total amount of paid orders?"
}
for name in ("baseline", "candidate"):
    sql = json.loads(Path(f"shop/{name}.json").read_text())["paid"]
    Path(f"evaluation/{name}.json").write_text(json.dumps({"paid": sql}))
PY
status=0
schema-safe-bench check --suite evaluation/suite.yaml --baseline evaluation/baseline.json \
  --candidate evaluation/candidate.json || status=$?
test "$status" -eq 1
