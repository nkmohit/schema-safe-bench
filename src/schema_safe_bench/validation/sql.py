"""Parser-backed SQLite read-query validation."""

from sqlglot import exp, parse
from sqlglot.errors import ParseError, SqlglotError, TokenError
from sqlglot.optimizer.qualify import qualify

from schema_safe_bench.models import Catalog, ValidationIssue, ValidationResult

_BLOCKED_FUNCTIONS = {"load_extension", "readfile", "writefile"}


class SqlValidator:
    """Validate one candidate against the read-only policy and real catalog."""

    def __init__(
        self, catalog: Catalog, *, max_query_length: int = 20_000, preserve_input: bool = False
    ) -> None:
        self.preserve_input = preserve_input
        self.catalog = catalog
        self.max_query_length = max_query_length
        self._tables = {table.name.casefold(): table for table in catalog.tables}

    def validate(self, sql: str) -> ValidationResult:
        candidate = sql.strip()
        if candidate.upper() == "ABSTAIN":
            return ValidationResult(status="abstain")
        if not candidate:
            return self._invalid("empty_query", "Candidate SQL is empty")
        if len(candidate) > self.max_query_length:
            return self._invalid(
                "query_too_long", f"Query exceeds {self.max_query_length} characters"
            )
        # SQLGlot logs the query prefix for unsupported syntax by default.
        options = {"error_message_context": 0} if self.preserve_input else {}
        try:
            statements = [
                statement for statement in parse(candidate, read="sqlite", **options) if statement
            ]
        except (ParseError, TokenError) as exc:
            return self._invalid("parse_error", str(exc))
        # SQLGlot represents comments following a terminator as a Semicolon node.
        if self.preserve_input and statements and isinstance(statements[-1], exp.Semicolon):
            statements.pop()
        if len(statements) != 1:
            return self._invalid("statement_count", "Exactly one SQL statement is required")

        statement = statements[0]
        if not isinstance(statement, exp.Query):
            return self._invalid(
                "non_read_query", "Only SELECT or read-only WITH queries are allowed"
            )

        issues: list[ValidationIssue] = []
        for function in statement.find_all(exp.Func):
            function_name = (
                function.name if isinstance(function, exp.Anonymous) else function.sql_name()
            ).casefold()
            if function_name in _BLOCKED_FUNCTIONS:
                issues.append(
                    ValidationIssue(
                        code="blocked_function",
                        message=f"Function {function_name!r} is blocked",
                        identifier=function_name,
                    )
                )

        # SQLGlot may parse a bare identifier in a CTE body as a Column.
        # It has no output projection and is not a SQLite select-statement.
        if self.preserve_input and any(
            not isinstance(cte.this, (exp.Query, exp.Values)) for cte in statement.find_all(exp.CTE)
        ):
            return self._invalid("parse_error", "A CTE body must be a query")

        cte_names = {
            cte.alias_or_name.casefold() for cte in statement.find_all(exp.CTE) if cte.alias_or_name
        }
        alias_to_table: dict[str, str] = {}
        scoped_tables: dict[tuple[int, str], str] = {}
        referenced_tables: list[str] = []
        for table_ref in statement.find_all(exp.Table):
            name = table_ref.name
            if not name or name.casefold() in cte_names:
                continue
            table = self._tables.get(name.casefold())
            if table is None:
                issues.append(
                    ValidationIssue(
                        code="unknown_table",
                        message=f"Unknown table {name!r}",
                        identifier=name,
                    )
                )
                continue
            canonical = table.name
            referenced_tables.append(canonical)
            if self.preserve_input:
                # A UNION branch or nested SELECT can reuse an outer alias.
                # Keep the historical study's flat lookup separate.
                scope = table_ref.find_ancestor(exp.Select)
                scoped_tables[id(scope), table_ref.alias_or_name.casefold()] = canonical
            alias_to_table[canonical.casefold()] = canonical
            if table_ref.alias:
                alias_to_table[table_ref.alias.casefold()] = canonical

        available_columns = {
            table_name: {
                column.name.casefold(): column.name
                for column in self._tables[table_name.casefold()].columns
            }
            for table_name in set(
                referenced_tables if self.preserve_input else alias_to_table.values()
            )
        }

        virtual_columns = self._virtual_output_columns(statement)
        for table_ref in statement.find_all(exp.Table):
            virtual_name = table_ref.name.casefold()
            if virtual_name in virtual_columns and table_ref.alias:
                virtual_columns[table_ref.alias.casefold()] = virtual_columns[virtual_name]
        select_aliases = {
            expression.alias.casefold()
            for select in statement.find_all(exp.Select)
            for expression in select.expressions
            if expression.alias
        }
        referenced_columns: list[str] = []
        for column in statement.find_all(exp.Column):
            name = column.name
            if name == "*":
                continue
            qualifier = column.table.casefold() if column.table else None
            if qualifier in virtual_columns:
                if virtual_columns[qualifier] and name.casefold() not in virtual_columns[qualifier]:
                    issues.append(self._unknown_column(name, column.table))
                continue
            if qualifier:
                table_name = (
                    self._local_source(column, scoped_tables, available_columns)
                    if self.preserve_input
                    else alias_to_table.get(qualifier)
                )
                if table_name is None:
                    issues.append(
                        ValidationIssue(
                            code="unknown_qualifier",
                            message=f"Unknown table or alias {column.table!r}",
                            identifier=column.table,
                        )
                    )
                elif name.casefold() not in available_columns[table_name]:
                    issues.append(self._unknown_column(name, column.table))
                else:
                    canonical_column = available_columns[table_name][name.casefold()]
                    referenced_columns.append(f"{table_name}.{canonical_column}")
            elif name.casefold() not in select_aliases:
                matching_tables = [
                    table_name
                    for table_name, names in available_columns.items()
                    if name.casefold() in names
                ]
                if not matching_tables and available_columns:
                    issues.append(self._unknown_column(name))
                else:
                    referenced_columns.extend(
                        f"{table_name}.{available_columns[table_name][name.casefold()]}"
                        for table_name in matching_tables
                    )

        if (
            self.preserve_input
            and virtual_columns
            and issues
            and all(issue.code == "unknown_column" for issue in issues)
        ):
            # The flat lookup above misses unqualified CTE outputs and columns
            # inherited from a wildcard alongside named projections. Resolve
            # these against the catalog in scope, without rewriting submitted SQL.
            schema = {
                name: dict.fromkeys(columns, "UNKNOWN")
                for name, columns in available_columns.items()
            }
            try:
                qualify(statement.copy(), dialect="sqlite", schema=schema, infer_schema=False)
            except SqlglotError:
                pass
            else:
                issues.clear()

        if issues:
            return ValidationResult(
                status="invalid",
                issues=issues,
                referenced_tables=sorted(set(referenced_tables), key=str.casefold),
                referenced_columns=sorted(set(referenced_columns), key=str.casefold),
            )
        return ValidationResult(
            status="valid",
            # Local suites score the submitted SQL. Re-rendering can accidentally
            # repair syntax or remove a CTE column list. Keep the original study default.
            normalized_sql=sql
            if self.preserve_input
            else statement.sql(dialect="sqlite", pretty=False),
            referenced_tables=sorted(set(referenced_tables), key=str.casefold),
            referenced_columns=sorted(set(referenced_columns), key=str.casefold),
        )

    @staticmethod
    def _local_source(
        column: exp.Column,
        sources: dict[tuple[int, str], str],
        columns: dict[str, dict[str, str]],
    ) -> str | None:
        qualifier = column.table.casefold()
        scope = column.find_ancestor(exp.Select, exp.SetOperation)
        if isinstance(scope, exp.SetOperation):
            # A compound ORDER BY may refer to either branch, left to right.
            branches = [scope]
            while branches:
                branch = branches.pop()
                if isinstance(branch, exp.SetOperation):
                    branches.extend((branch.expression, branch.this))
                    continue
                table = sources.get((id(branch), qualifier))
                if table and column.name.casefold() in columns[table]:
                    return table
            return None

        # SQLite looks for a matching alias *and* column before stopping.
        # Retain the nearest alias to distinguish a missing column from an unknown source.
        nearest = None
        while scope is not None:
            table = sources.get((id(scope), qualifier))
            if table is not None:
                if column.name.casefold() in columns[table]:
                    return table
                nearest = nearest or table
            scope = scope.find_ancestor(exp.Select)
        return nearest

    @staticmethod
    def _virtual_output_columns(statement: exp.Expression) -> dict[str, set[str]]:
        output: dict[str, set[str]] = {}
        for cte in statement.find_all(exp.CTE):
            name = cte.alias_or_name.casefold()
            explicit = {column.casefold() for column in cte.alias_column_names}
            if explicit:
                output[name] = explicit
                continue
            query = cte.this
            output[name] = {
                column.casefold() for column in query.named_selects if column and column != "*"
            }
        for subquery in statement.find_all(exp.Subquery):
            name = subquery.alias_or_name.casefold()
            if not name:
                continue
            explicit = {column.casefold() for column in subquery.alias_column_names}
            output[name] = explicit or {
                column.casefold()
                for column in subquery.this.named_selects
                if column and column != "*"
            }
        return output

    @staticmethod
    def _unknown_column(name: str, qualifier: str | None = None) -> ValidationIssue:
        identifier = f"{qualifier}.{name}" if qualifier else name
        return ValidationIssue(
            code="unknown_column",
            message=f"Unknown column {identifier!r}",
            identifier=identifier,
        )

    @staticmethod
    def _invalid(code: str, message: str) -> ValidationResult:
        return ValidationResult(
            status="invalid", issues=[ValidationIssue(code=code, message=message)]
        )
