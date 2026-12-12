import json
from pathlib import Path

from schema_safe_bench.catalog import extract_catalog, write_catalog


def test_extract_catalog_includes_columns_and_foreign_keys(sample_database: Path) -> None:
    catalog = extract_catalog(sample_database, db_id="shop")

    assert catalog.table_names == {"customers", "orders"}
    assert catalog.columns_by_table()["orders"] == {"order_id", "customer_id", "amount"}
    orders = next(table for table in catalog.tables if table.name == "orders")
    assert orders.foreign_keys[0].to_table == "customers"
    assert orders.foreign_keys[0].from_column == "customer_id"
    assert catalog.database_path == "shop.sqlite"


def test_write_catalog_creates_stable_json(sample_database: Path, tmp_path: Path) -> None:
    output = tmp_path / "nested" / "catalog.json"
    write_catalog(extract_catalog(sample_database), output)

    payload = json.loads(output.read_text())
    assert payload["db_id"] == "shop"
    assert [table["name"] for table in payload["tables"]] == ["customers", "orders"]


def test_extract_catalog_requires_existing_database(tmp_path: Path) -> None:
    missing = tmp_path / "missing.sqlite"
    try:
        extract_catalog(missing)
    except FileNotFoundError as exc:
        assert exc.args[0] == missing
    else:
        raise AssertionError("missing database should fail")


def test_resolve_implicit_and_case_variant_foreign_keys(tmp_path: Path) -> None:
    import sqlite3

    from schema_safe_bench.execution import execute_read_only
    from schema_safe_bench.retrieval import full_schema_pack
    from schema_safe_bench.validation import SqlValidator

    db = tmp_path / "shop ?#%20.sqlite"
    with sqlite3.connect(db) as connection:
        connection.executescript("""
            CREATE TABLE Child (
                first INTEGER, second INTEGER,
                link INTEGER REFERENCES Parent,
                explicit INTEGER REFERENCES PARENT("KEY ID"),
                FOREIGN KEY (first, second) REFERENCES compound
            );
            CREATE TABLE Parent ("Key ID" INTEGER PRIMARY KEY);
            CREATE TABLE Compound (alpha INTEGER, beta INTEGER, PRIMARY KEY (beta, alpha));
        """)
    catalog = extract_catalog(db)
    assert catalog.catalog_version == "2"
    pack = full_schema_pack(catalog)
    assert pack.foreign_keys == [
        "Child.explicit -> Parent.Key ID",
        "Child.first -> Compound.beta",
        "Child.link -> Parent.Key ID",
        "Child.second -> Compound.alpha",
    ]
    result = execute_read_only(db, SqlValidator(catalog).validate("SELECT COUNT(*) FROM Child"))
    assert result.rows == [[0]]


def test_reject_implicit_key_with_inconsistent_width(tmp_path: Path) -> None:
    import sqlite3

    import pytest

    db = tmp_path / "bad.sqlite"
    with sqlite3.connect(db) as connection:
        connection.executescript("""
            CREATE TABLE parent (a INTEGER, b INTEGER, PRIMARY KEY (a, b));
            CREATE TABLE child (link INTEGER REFERENCES parent);
        """)
    with pytest.raises(ValueError, match="parent key width"):
        extract_catalog(db)
