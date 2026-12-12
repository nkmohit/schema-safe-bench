"""Turn reviewed task records and a controlled SQLite snapshot into a local suite."""

import csv
import json
import os
import shutil
from contextlib import suppress
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml
from pydantic import ValidationError

from schema_safe_bench.check import CheckError, Suite, SuiteTask, _compare, _database_digest

_FIELDS = ["task_id", "question", "policy", "reference_sql", "counterexample_sql"]


def write_template(output: Path) -> None:
    with open(
        output,
        "x",
        encoding="utf-8",
        newline="",
        opener=lambda path, flags: os.open(path, flags, 0o600),
    ) as stream:
        csv.writer(stream).writerow(_FIELDS)


def _read_tasks(path: Path, suite_id: str) -> tuple[Suite, dict[str, str]]:
    tasks = []
    examples = {}
    try:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.reader(stream, strict=True)
            if next(reader, None) != _FIELDS:
                raise CheckError("Expected CSV header " + ",".join(_FIELDS))
            for number, row in enumerate(reader, start=2):
                if not row:
                    continue
                if len(row) != len(_FIELDS) or any("\x00" in field for field in row):
                    raise CheckError(f"Expected five text fields in CSV record {number}")
                fields = dict(zip(_FIELDS, row, strict=True))
                wrong = fields.pop("counterexample_sql").strip()
                if not wrong:
                    raise CheckError(f"Missing counterexample_sql in CSV record {number}")
                try:
                    task = SuiteTask.model_validate(fields)
                except ValidationError as exc:
                    field = exc.errors()[0]["loc"][0]
                    raise CheckError(f"Invalid {field} in CSV record {number}") from None
                if task.task_id in examples:
                    raise CheckError(f"Duplicate task ID in CSV record {number}")
                tasks.append(task)
                examples[task.task_id] = wrong
    except (csv.Error, UnicodeError):
        raise CheckError("Invalid task CSV. Check UTF-8, quoting and field lengths.") from None
    if not tasks:
        raise CheckError("Add at least one reviewed task to the CSV")
    try:
        suite = Suite(format_version="1", suite_id=suite_id, database="fixture.sqlite", tasks=tasks)
    except ValidationError:
        raise CheckError(
            "Invalid suite ID. Use 1-128 letters, digits, dots, underscores or hyphens."
        ) from None
    return suite, examples


def _static_digest(source: Path) -> str:
    journal = source.with_name(source.name + "-journal")
    if journal.exists() and journal.stat().st_size:
        raise CheckError("Use a static SQLite snapshot without a pending rollback journal")
    return _database_digest(source)


def _verify(spec: Suite, copy: Path, examples: dict[str, str]) -> None:
    # Repeat each reference as a positive control, within the evaluator only.
    # Neither control is saved as an application prediction.
    controls = {task.task_id: task.reference_sql for task in spec.tasks}
    report = _compare(spec, copy, controls, examples)
    for case in report["cases"]:
        key = case["task_id"]
        if case["baseline"] != "match":
            raise CheckError(f"Reference did not reproduce for task {key}")
        if case["candidate"] == "match":
            raise CheckError(
                f"Counterexample matches for task {key}. Review the fixture and policy."
            )
        if case["candidate"] != "different":
            raise CheckError(f"Counterexample must return a complete result for task {key}")


def build_suite(database: Path, tasks: Path, output: Path, suite_id: str) -> int:
    """Check every counterexample on the copy. Only publish suite.yaml after all pass."""
    spec, examples = _read_tasks(tasks, suite_id)
    source = database.resolve(strict=True)
    if not source.is_file() or not source.stat().st_size:
        raise CheckError("Expected a nonempty static SQLite database")
    digest = _static_digest(source)
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    created: dict[Path, os.stat_result] = {}

    def new_file(name: str, data: bytes) -> None:
        with (output / name).open("xb") as stream:
            created[output / name] = os.fstat(stream.fileno())
            stream.write(data)

    complete = False
    try:
        new_file(".gitignore", b"*\n")
        # A read-only SQLite connection can still create WAL sidecars.
        # Keep them in scratch space, even when a case fails.
        with TemporaryDirectory(dir=output) as scratch:
            copy = Path(scratch) / spec.database
            with source.open("rb") as original, copy.open("xb") as target:
                shutil.copyfileobj(original, target)
            if _static_digest(source) != digest or _database_digest(copy) != digest:
                raise CheckError("Database changed while copying. Use a static SQLite snapshot.")
            _verify(spec, copy, examples)
            # Publish without replacing a destination created while we checked.
            identity = copy.stat()
            os.link(copy, output / spec.database)
            created[output / spec.database] = identity

        questions = {task.task_id: task.question for task in spec.tasks}
        new_file("questions.json", (json.dumps(questions, indent=2) + "\n").encode())
        definition = spec.model_dump(mode="json", exclude={"execution"})
        new_file("suite.yaml", yaml.safe_dump(definition, sort_keys=False).encode())
        complete = True
        return len(questions)
    finally:
        if not complete:
            for path in reversed(created):
                with suppress(OSError):
                    if os.path.samestat(created[path], path.lstat()):
                        path.unlink()
            with suppress(OSError):
                output.rmdir()
