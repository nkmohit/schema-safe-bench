"""User-facing diagnostics for local suites must not include query text."""

import json

import pytest
import yaml
from typer.testing import CliRunner

from schema_safe_bench.cli import app
from schema_safe_bench.shop import create_shop


@pytest.mark.parametrize("source", ["baseline", "candidate", "reference"])
@pytest.mark.parametrize("nested", [False, True])
def test_parser_diagnostics_omit_query_text(tmp_path, caplog, source, nested):
    root = tmp_path / "shop"
    create_shop(root)
    secret = "private_marker"
    sql = (
        "SELECT " + "(" * 500 + f"'{secret}'" + ")" * 500
        if nested
        else f"EXPLAIN QUERY PLAN SELECT '{secret}' FROM orders"
    )
    suite = root / "suite.yaml"
    if source == "reference":
        spec = yaml.safe_load(suite.read_text())
        spec["tasks"][0]["reference_sql"] = sql
        suite.write_text(yaml.safe_dump(spec))
    else:
        path = root / f"{source}.json"
        values = json.loads(path.read_text())
        values["paid"] = sql
        path.write_text(json.dumps(values))

    result = CliRunner().invoke(
        app,
        [
            "check",
            "--suite",
            str(suite),
            "--baseline",
            str(root / "baseline.json"),
            "--candidate",
            str(root / "candidate.json"),
        ],
    )
    assert secret not in caplog.text + result.output
    if nested or source == "reference":
        assert result.exit_code == 2
        assert "paid" in result.output
    else:
        assert result.exit_code == (1 if source == "candidate" else 0)
        assert "invalid" in result.output
