"""Offline regression checks against a trusted, static SQLite test fixture."""

import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import Field, StringConstraints, ValidationError

from schema_safe_bench.catalog import extract_catalog
from schema_safe_bench.evaluation import compare_results
from schema_safe_bench.execution import execute_read_only
from schema_safe_bench.models import ExecutionLimits, ExecutionResult, StrictModel, ValidationResult
from schema_safe_bench.validation import SqlValidator

Identifier = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_.-]{1,128}$")]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class CheckError(ValueError):
    """The suite cannot be scored reliably. Safe to display without SQL or row data."""


class SuiteTask(StrictModel):
    task_id: Identifier
    question: Text
    reference_sql: Text
    policy: Literal["bag", "set", "ordered"] = "bag"


class _SuiteDefinition(StrictModel):
    suite_id: Identifier
    tasks: list[SuiteTask] = Field(min_length=1)
    execution: ExecutionLimits = Field(default_factory=ExecutionLimits)


class Suite(_SuiteDefinition):
    format_version: Literal["1"]
    database: Text


class SnapshotSuite(_SuiteDefinition):
    format_version: Literal["2"]
    # Never coerce a YAML binary key into a duplicate snapshot name.
    snapshots: dict[Annotated[Identifier, Field(strict=True)], Text] = Field(min_length=1)


class _SuiteLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        mapping = super().construct_mapping(node, deep=deep)
        if len(mapping) != len(node.value):
            raise CheckError("Duplicate field in suite YAML")
        return mapping


def _read_suite(path: Path) -> Suite | SnapshotSuite:
    try:
        payload = yaml.load(path.read_text(encoding="utf-8"), Loader=_SuiteLoader)
    except CheckError:
        raise
    except OSError:
        raise CheckError("Cannot read suite YAML") from None
    except (yaml.YAMLError, ValueError, OverflowError, RecursionError, LookupError, AttributeError):
        raise CheckError("Invalid suite YAML") from None
    model = (
        SnapshotSuite
        if isinstance(payload, dict) and payload.get("format_version") == "2"
        else Suite
    )
    try:
        suite = model.model_validate(payload)
    except ValidationError as error:
        # Do not echo input values, unknown user keys, questions or SQL in CI output.
        location = error.errors()[0]["loc"]
        if location[:1] == ("snapshots",):
            # The remaining location includes a user-supplied snapshot key.
            raise CheckError("Invalid suite field: snapshots") from None
        fields = [
            str(key)
            for key in location
            if key in model.model_fields
            or key in SuiteTask.model_fields
            or key in ExecutionLimits.model_fields
            or isinstance(key, int)
        ]
        raise CheckError(f"Invalid suite field: {'.'.join(fields) or 'root'}") from None
    if len({t.task_id for t in suite.tasks}) != len(suite.tasks):
        raise CheckError("Duplicate task ID in suite")
    return suite


def _database_path(root: Path, name: str) -> Path:
    if "\x00" in name:
        raise CheckError("Invalid database path")
    try:
        database = (root / name).resolve()
    except (OSError, RuntimeError):
        raise CheckError("Cannot resolve database path") from None
    if Path(name).is_absolute() or not database.is_relative_to(root):
        raise CheckError("Database must be a relative path inside the suite directory")
    if not database.is_file():
        raise CheckError("Suite database does not exist")
    return database


def _load_suite(path: Path) -> tuple[Suite, Path]:
    """Live Studio edits a single database. Saved reports support multiple snapshots."""
    suite = _read_suite(path)
    if isinstance(suite, SnapshotSuite):
        raise CheckError("Use check --json for multiple snapshots, then open the report in Studio.")
    return suite, _database_path(path.resolve().parent, suite.database)


def _predictions(path: Path, ids: set[str], label: str) -> dict[str, str]:
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise CheckError(f"Duplicate task ID in {label} predictions")
        return result

    try:
        data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)
    except CheckError:
        raise
    except OSError:
        raise CheckError(f"Cannot read {label} JSON") from None
    except (ValueError, RecursionError):
        raise CheckError(f"Invalid {label} JSON") from None
    if not isinstance(data, dict):
        raise CheckError(f"Expected {label} JSON object mapping task IDs to SQL strings")
    if set(data) != ids:
        missing = sorted(ids - data.keys())
        extra = len(data.keys() - ids)
        raise CheckError(f"{label} IDs differ from suite: missing {missing}, {extra} extra")
    for key, value in data.items():
        if not isinstance(value, str) or not value.strip():
            raise CheckError(f"Expected SQL or ABSTAIN in {label} for task {key}")
    return data


def _database_digest(database: Path) -> str:
    wal = database.with_name(database.name + "-wal")
    if wal.exists() and wal.stat().st_size:
        raise CheckError("Use a static SQLite snapshot without pending WAL entries")
    with database.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _validate(validator: SqlValidator, sql: str, task_id: str) -> ValidationResult:
    try:
        return validator.validate(sql)
    except RecursionError:
        raise CheckError(f"SQL nesting exceeds the parser limit for task {task_id}") from None


def _score(
    task: SuiteTask,
    sql: str,
    reference: ExecutionResult,
    validator: SqlValidator,
    database: Path,
    limits: ExecutionLimits,
) -> tuple[str, bool | None]:
    validation = _validate(validator, sql, task.task_id)
    if validation.status == "abstain":
        return "abstained", None
    if not validation.accepted:
        return "invalid", None
    result = execute_read_only(database, validation, limits=limits)
    if (
        result.truncated
        or result.status == "interrupted"
        or result.error_type == "database_not_found"
    ):
        raise CheckError(f"Incomplete prediction result for task {task.task_id}")
    if result.status != "success":
        return "execution_error", None

    bag_match = compare_results(result, reference, policy="strict-v1").equivalent
    if task.policy == "bag":
        match = bag_match
    elif task.policy == "ordered":
        match = compare_results(
            result, reference, policy="strict-v1", order_sensitive=True
        ).equivalent
    else:
        match = compare_results(result, reference, policy="bird-execution-v1").equivalent
    return ("match" if match else "different"), bag_match


def check_suite(suite: Path, baseline: Path, candidate: Path) -> dict:
    """Score two complete prediction files, returning a redacted, JSON-ready report.

    Version 1 scores a single database. Version 2 returns an ordered list of
    named snapshots, each with a version 1 report or a redacted error. Invalid
    shared inputs raise CheckError before any snapshot is evaluated.
    """
    spec = _read_suite(suite)
    root = suite.resolve().parent
    ids = {t.task_id for t in spec.tasks}
    before = _predictions(baseline, ids, "baseline")
    after = _predictions(candidate, ids, "candidate")
    if isinstance(spec, Suite):
        return _compare(spec, _database_path(root, spec.database), before, after)

    snapshots = []
    for name, filename in spec.snapshots.items():
        try:
            database = _database_path(root, filename)
            report = _compare(spec, database, before, after, snapshot_id=name)
        except CheckError as exc:
            snapshots.append({"snapshot_id": name, "error": str(exc)})
        except (OSError, sqlite3.Error, UnicodeError):
            # Driver and filesystem errors may include file paths or private schema details.
            snapshots.append({"snapshot_id": name, "error": "Cannot read SQLite snapshot"})
        else:
            snapshots.append({"snapshot_id": name, "report": report})
    return {"format_version": "2", "suite_id": spec.suite_id, "snapshots": snapshots}


def _compare(
    spec: Suite | SnapshotSuite,
    database: Path,
    before: dict[str, str],
    after: dict[str, str],
    *,
    snapshot_id: str | None = None,
) -> dict:
    digest = _database_digest(database)
    # A sibling snapshot's name, position or path must not affect this fingerprint.
    definition = spec.model_dump(mode="json", exclude={"snapshots"})
    if isinstance(spec, SnapshotSuite):
        assert snapshot_id is not None
        definition.update(snapshot_id=snapshot_id, database=spec.snapshots[snapshot_id])
    identity = {"suite": definition, "database_sha256": digest}
    encoded = json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()
    try:
        validator = SqlValidator(extract_catalog(database, local_suite=True), preserve_input=True)
    except ValueError:
        raise CheckError("Cannot resolve the SQLite catalog. Check keys and identifiers.") from None
    cases = []
    for task in spec.tasks:
        key = task.task_id
        reference = execute_read_only(
            database, _validate(validator, task.reference_sql, key), limits=spec.execution
        )
        if reference.status != "success" or reference.truncated:
            raise CheckError(f"Invalid or incomplete reference for task {key}")
        old, old_bag = _score(task, before[key], reference, validator, database, spec.execution)
        new, new_bag = _score(task, after[key], reference, validator, database, spec.execution)
        change = "unchanged"
        if old == "match" and new != "match":
            change = "regression"
        elif old != "match" and new == "match":
            change = "improvement"
        cases.append(
            {
                "task_id": key,
                "policy": task.policy,
                "baseline": old,
                "candidate": new,
                "change": change,
                "baseline_bag_match": old_bag,
                "candidate_bag_match": new_bag,
            }
        )
    if _database_digest(database) != digest:
        raise CheckError("Database changed during the check. Use a static SQLite snapshot.")
    return {
        "format_version": "1",
        "suite_id": spec.suite_id,
        "suite_sha256": hashlib.sha256(encoded).hexdigest(),
        "tasks": len(cases),
        "baseline_correct": sum(case["baseline"] == "match" for case in cases),
        "candidate_correct": sum(case["candidate"] == "match" for case in cases),
        "regressions": [case["task_id"] for case in cases if case["change"] == "regression"],
        "improvements": [case["task_id"] for case in cases if case["change"] == "improvement"],
        "cases": cases,
    }
