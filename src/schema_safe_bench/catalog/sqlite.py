"""Read-only SQLite catalog extraction."""

import json
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

from schema_safe_bench.models import Catalog, Column, ForeignKey, Table


def _connect_read_only(path: Path) -> sqlite3.Connection:
    if not path.is_file():
        raise FileNotFoundError(path)
    connection = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def _resolve_foreign_keys(
    table: Table, rows: list[sqlite3.Row], tables: dict[str, Table]
) -> list[ForeignKey]:
    """SQLite REFERENCES parent omits column names and follows parent PK order."""
    widths = Counter(row["id"] for row in rows)
    sources = {column.name.casefold(): column.name for column in table.columns}
    keys = []
    for row in rows:
        source = sources.get(row["from"].casefold())
        if source is None:
            raise ValueError(f"unresolved foreign key in {table.name}: unknown child column")
        parent = tables.get(row["table"].casefold())
        if parent is None:
            raise ValueError(f"unresolved foreign key in {table.name}: unknown parent table")
        target = row["to"]
        if target is None:
            primary_key = sorted(
                (c for c in parent.columns if c.primary_key_position),
                key=lambda c: c.primary_key_position,
            )
            if len(primary_key) != widths[row["id"]]:
                raise ValueError(f"foreign key in {table.name} does not match parent key width")
            target = primary_key[row["seq"]].name
        columns = {c.name.casefold(): c.name for c in parent.columns}
        if target.casefold() not in columns:
            raise ValueError(f"unresolved foreign key in {table.name}: unknown parent column")
        keys.append(
            ForeignKey(
                id=row["id"],
                sequence=row["seq"],
                from_column=source,
                to_table=parent.name,
                to_column=columns[target.casefold()],
                on_update=row["on_update"],
                on_delete=row["on_delete"],
            )
        )
    return keys


def extract_catalog(path: Path, *, db_id: str | None = None, local_suite: bool = False) -> Catalog:
    """Extract schema without row data. Only local suites include views and generated columns."""
    with closing(_connect_read_only(path)) as connection:
        table_rows = connection.execute(
            """
            SELECT name, type
            FROM sqlite_schema
            WHERE (type = 'table' OR (? AND type = 'view')) AND name NOT LIKE 'sqlite_%'
            ORDER BY name COLLATE NOCASE
            """,
            (local_suite,),
        ).fetchall()
        tables: dict[str, Table] = {}
        foreign_keys: dict[str, list[sqlite3.Row]] = {}
        # xinfo distinguishes ordinary (0), hidden virtual-table (1), and
        # generated columns (2 or 3). Keep hidden columns out of both modes.
        column_query = (
            "SELECT * FROM pragma_table_xinfo(?) WHERE hidden IN (0, 2, 3)"
            if local_suite
            else "SELECT * FROM pragma_table_info(?)"
        )
        for table_row in table_rows:
            name = str(table_row["name"])
            try:
                column_rows = connection.execute(column_query, (name,)).fetchall()
            except sqlite3.OperationalError as exc:
                # Broken views can coexist with unrelated, usable tables.
                if table_row["type"] == "view" and exc.sqlite_errorcode == sqlite3.SQLITE_ERROR:
                    continue
                raise
            foreign_keys[name] = connection.execute(
                "SELECT * FROM pragma_foreign_key_list(?)", (name,)
            ).fetchall()
            columns = [
                Column(
                    name=str(row["name"]),
                    data_type=str(row["type"] or ""),
                    nullable=not bool(row["notnull"]),
                    default=None if row["dflt_value"] is None else str(row["dflt_value"]),
                    primary_key_position=int(row["pk"]),
                )
                for row in column_rows
            ]
            if name.casefold() in tables:
                raise ValueError(f"ambiguous case-folded table name {name!r}")
            tables[name.casefold()] = Table(name=name, columns=columns)
    for table in tables.values():
        table.foreign_keys = _resolve_foreign_keys(table, foreign_keys[table.name], tables)
    return Catalog(
        db_id=db_id or path.stem,
        database_path=path.name,
        tables=list(tables.values()),
        catalog_version="2",
    )


def write_catalog(catalog: Catalog, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(catalog.model_dump(), indent=2, sort_keys=True)
    path.write_text(payload + "\n", encoding="utf-8")
