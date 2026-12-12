import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from schema_safe_bench.catalog import extract_catalog
from schema_safe_bench.execution import execute_read_only
from schema_safe_bench.models import ExecutionLimits, ExecutionResult, ValidationResult
from schema_safe_bench.validation import SqlValidator


def test_execute_valid_query_with_row_cap(sample_database: Path) -> None:
    validator = SqlValidator(extract_catalog(sample_database))
    validation = validator.validate("SELECT order_id FROM orders ORDER BY order_id")

    result = execute_read_only(sample_database, validation, limits=ExecutionLimits(row_limit=2))

    assert result.status == "success"
    assert result.rows == [[10], [11]]
    assert result.truncated
    assert result.columns == ["order_id"]


def test_execution_requires_validation(sample_database: Path) -> None:
    result = execute_read_only(sample_database, ValidationResult(status="invalid"))
    assert result.status == "rejected"
    assert result.error_type == "validation_required"


def test_execution_reports_missing_database(tmp_path: Path) -> None:
    result = execute_read_only(
        tmp_path / "missing.sqlite",
        ValidationResult(status="valid", normalized_sql="SELECT 1"),
    )
    assert result.status == "error"
    assert result.error_type == "database_not_found"


def test_missing_function_named_interrupted_is_an_execution_error(sample_database: Path) -> None:
    validator = SqlValidator(extract_catalog(sample_database))
    validation = validator.validate("SELECT interrupted(amount) FROM orders")

    result = execute_read_only(sample_database, validation)

    assert result.status == "error"
    assert result.error_type == "sqlite_operational_error"


def test_operational_error_without_sqlite_code(
    sample_database: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail_connect(*args, **kwargs):
        raise sqlite3.OperationalError("interrupted")

    validation = SqlValidator(extract_catalog(sample_database)).validate("SELECT 1")
    monkeypatch.setattr(sqlite3, "connect", fail_connect)

    result = execute_read_only(sample_database, validation)

    assert result.status == "error"
    assert result.error_type == "sqlite_operational_error"


def test_read_only_connection_does_not_mutate_database(sample_database: Path) -> None:
    validator = SqlValidator(extract_catalog(sample_database))
    rejected = validator.validate("UPDATE orders SET amount = 0")

    result = execute_read_only(sample_database, rejected)

    assert result.status == "rejected"


@pytest.mark.parametrize("interval", [1, 500, 900, 1_000, 5_000])
def test_vm_budget_interrupts_without_an_extra_progress_interval(
    tmp_path: Path, interval: int
) -> None:
    database = tmp_path / "orders.sqlite"
    with closing(sqlite3.connect(database)) as connection:
        connection.execute("CREATE TABLE orders (amount INTEGER)")
        connection.executemany("INSERT INTO orders VALUES (?)", [(1,)] * 400)
        connection.commit()

    validator = SqlValidator(extract_catalog(database))
    validation = validator.validate("SELECT SUM(amount) FROM orders")

    def run(budget: int) -> ExecutionResult:
        limits = ExecutionLimits(vm_step_budget=budget, progress_interval=interval)
        return execute_read_only(database, validation, limits=limits)

    # A plain aggregate takes about three VM instructions per row. Neither a
    # large progress interval nor a remainder should change the verdict.
    interrupted = run(1_000)
    assert interrupted.status == "interrupted"
    assert interrupted.error_type == "query_budget_exceeded"
    assert interrupted.rows == []
    complete = run(1_500)
    assert complete.status == "success"
    assert complete.rows == [[400]]
