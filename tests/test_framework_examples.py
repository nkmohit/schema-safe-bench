"""Exercise the standalone adapter boundaries without optional framework installs."""

import importlib.util
import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from schema_safe_bench.check import CheckError
from schema_safe_bench.predictions import save_predictions

ROOT = Path(__file__).resolve().parents[1] / "examples/frameworks"
spec = importlib.util.spec_from_file_location("framework_adapters", ROOT / "adapters.py")
adapters = importlib.util.module_from_spec(spec)
spec.loader.exec_module(adapters)


@pytest.mark.parametrize(
    "response",
    [
        None,
        11,
        "",
        "It is 42",
        {"sql": "SELECT 1"},
        ["SELECT 1"],
        "SELECT 1; SELECT 2",
        "SELECT 1; -- trailing\nSELECT 2",
        "UPDATE orders SET amount=0",
        "SELECT",
        "SELECT (",
        "```sql\nSELECT 1\n```",
    ],
)
def test_invalid_response_is_not_published(tmp_path, response):
    inputs = tmp_path / "questions.json"
    inputs.write_text('{"valid":"How much?", "broken":"How many?"}')
    output = tmp_path / "after.json"
    chain = Mock()
    chain.invoke.side_effect = ["SELECT 1", response]
    with pytest.raises(CheckError, match="broken"):
        save_predictions(inputs, output, adapters.langchain_sql(chain))
    assert not output.exists()


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT 1; -- trailing",
        "SELECT ';' AS result",
        "WITH q AS (SELECT 1) SELECT * FROM q;",
        "ABSTAIN",
    ],
)
def test_chain_receives_question_only(tmp_path, sql):
    inputs = tmp_path / "questions.json"
    inputs.write_text('{"paid":"How much?"}')
    output = tmp_path / "after.json"
    chain = Mock()
    chain.invoke.return_value = sql
    save_predictions(inputs, output, adapters.langchain_sql(chain))
    chain.invoke.assert_called_once_with({"question": "How much?"})
    assert json.loads(output.read_text()) == {"paid": sql}


@pytest.mark.parametrize(
    "metadata",
    [
        None,
        {},
        {"result": "SELECT 1"},
        {"sql_query": None},
        {"sql_query": "42"},
        {"sql_query": "SELECT 1", "result": "SELECT 2"},
    ],
)
def test_llamaindex_requires_unambiguous_metadata(metadata):
    with pytest.raises(ValueError):
        adapters._metadata_sql(metadata)


def test_llamaindex_prefers_explicit_query():
    sql = "SELECT count(*) FROM orders"
    assert adapters._metadata_sql({"sql_query": sql, "result": sql}) == sql
