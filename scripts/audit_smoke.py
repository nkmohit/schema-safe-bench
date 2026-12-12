"""Audit the published B0-B7 smoke traces without executing SQL or calling a model."""

import argparse
import json
from collections import defaultdict
from pathlib import Path

from schema_safe_bench.datasets import load_task_manifest
from schema_safe_bench.evaluation import compare_results, file_sha256, load_schema_evidence_report
from schema_safe_bench.models import (
    AuditTrace,
    Catalog,
    ForeignKey,
    SchemaEvidenceMetrics,
    SchemaPack,
    Table,
)
from schema_safe_bench.reporting import load_traces
from schema_safe_bench.retrieval import BM25Retriever, build_schema_documents, build_schema_pack
from schema_safe_bench.validation import SqlValidator

ROOT = Path(__file__).resolve().parents[1]
DEPTHS = (4, 8, 12, 16, 24, 32, 48, 64)


class AuditError(ValueError):
    """An inconsistency in the published smoke study."""


def trace_path(root: Path, method: str) -> Path:
    return root / f"results/{method.lower()}-openai-gpt-5-6-luna-smoke/trace.jsonl"


def load_runs(root: Path) -> dict[str, list[AuditTrace]]:
    manifest = load_task_manifest(root / "data/processed/manifests/bird-minidev-select-smoke.json")
    runs = {}
    for index in range(8):
        method = f"B{index}"
        path = trace_path(root, method)
        evidence = load_schema_evidence_report(
            root / f"results/schema-evidence-smoke/b{index}.json"
        )
        if evidence.source_trace_sha256 != file_sha256(path):
            raise AuditError(f"{method} trace digest differs from the evidence record")
        rows = load_traces(path)
        if [r.task_id for r in rows] != manifest.task_ids:
            raise AuditError(f"{method} task order or membership differs from the smoke manifest")
        for row, original in zip(rows, runs.get("B0", rows), strict=True):
            if (
                row.method_id != method
                or not row.schema_pack
                or not row.request_sha256
                or row.db_id != original.db_id
                or row.question != original.question
            ):
                raise AuditError(f"Unexpected trace metadata in {method} task {row.task_id}")
        runs[method] = rows
    return runs


def catalog_from_pack(row: AuditTrace) -> Catalog:
    """Recover only the catalog fields needed for the historical retrieval policy."""
    tables = {t.name: Table(name=t.name, columns=t.columns) for t in row.schema_pack.tables}
    for index, edge in enumerate(row.schema_pack.foreign_keys):
        source, target = edge.split(" -> ")
        child, column = source.split(".", 1)
        parent, key = target.split(".", 1)
        tables[child].foreign_keys.append(
            ForeignKey(
                id=index,
                sequence=0,
                from_column=column,
                to_table=parent,
                to_column=key,
                on_update="unknown",
                on_delete="unknown",
            )
        )
    return Catalog(db_id=row.db_id, database_path="unused", tables=list(tables.values()))


def visible_columns(pack: SchemaPack) -> set[str]:
    return {f"{table.name}.{column.name}" for table in pack.tables for column in table.columns}


def historical_text(pack: SchemaPack, full: SchemaPack) -> str:
    # v1 emitted all links between selected tables, including invalid endpoint hints.
    # Preserve that defect here only, so the historical control stays byte comparable.
    selected = {t.name for t in pack.tables}
    declarations = pack.serialized.split("\nFK ", 1)[0]
    edges = [
        f"FK {edge}"
        for edge in full.foreign_keys
        if all(endpoint.split(".", 1)[0] in selected for endpoint in edge.split(" -> "))
    ]
    return "\n".join([declarations, *edges])


def sweep(
    full: list[AuditTrace], control: list[AuditTrace], evidence: dict[str, SchemaEvidenceMetrics]
) -> list[dict]:
    totals = {k: {"k": k, "characters": 0, "complete": 0} for k in DEPTHS}
    for row, recorded in zip(full, control, strict=True):
        catalog = catalog_from_pack(row)
        documents = build_schema_documents(catalog)
        ranking = BM25Retriever(documents).retrieve(row.question, top_k=max(DEPTHS))
        for k in DEPTHS:
            pack = build_schema_pack(catalog, ranking[:k])
            text = historical_text(pack, row.schema_pack)
            if k == 12 and text != recorded.schema_pack.serialized:
                raise AuditError(f"B2 schema control differs on task {row.task_id}")
            required = evidence[row.task_id]
            complete = set(required.required_tables) <= {t.name for t in pack.tables} and set(
                required.required_columns
            ) <= visible_columns(pack)
            totals[k]["characters"] += len(text)
            totals[k]["complete"] += int(complete)
    return list(totals.values())


def diagnostics(rows: list[AuditTrace], validators: dict[str, SqlValidator]) -> dict:
    drift = {}
    missing, mislabeled, disagreements, unresolved = [], [], [], []
    for row in rows:
        key = row.task_id
        current = validators[key].validate(row.candidate_sql).status
        if row.validation.status != current:
            drift[key] = f"{row.validation.status} -> {current}"
        columns = visible_columns(row.schema_pack)
        if any(set(edge.split(" -> ")) - columns for edge in row.schema_pack.foreign_keys):
            unresolved.append(key)
        reference = row.reference_execution
        if reference.status != "success" or reference.truncated:
            missing.append(key)
            if row.failure_label == "semantic_mismatch":
                mislabeled.append(key)
        elif row.execution.status == "success" and not row.execution.truncated:
            bird = compare_results(row.execution, reference, policy="bird-execution-v1")
            bag = compare_results(row.execution, reference, policy="strict-v1")
            if bird.equivalent != bag.equivalent:
                disagreements.append(key)
    return {
        "validation_drift": drift,
        "unavailable_references": missing,
        "unavailable_mismatches": mislabeled,
        "bag_disagreements": disagreements,
        "unresolved_joins": unresolved,
    }


def audit(root: Path) -> dict:
    runs = load_runs(root)
    first = runs["B0"]
    evidence = load_schema_evidence_report(root / "results/schema-evidence-smoke/b0.json")
    if [(t.task_id, t.db_id) for t in evidence.tasks] != [(r.task_id, r.db_id) for r in first]:
        raise AuditError("B0 evidence does not match the full-schema traces")
    validators = {r.task_id: SqlValidator(catalog_from_pack(r)) for r in first}
    groups = defaultdict(list)
    for method in ("B0", "B1", "B2", "B3", "B4", "B5"):
        for row in runs[method]:
            groups[row.request_sha256].append(row)
    return {
        "tasks_per_method": len(first),
        "first_pass": {
            "records": sum(len(g) for g in groups.values()),
            "unique_digests": len(groups),
            "repeated_digests": sum(len(g) > 1 for g in groups.values()),
            "different_sql": sorted(
                g[0].task_id for g in groups.values() if len({r.candidate_sql for r in g}) > 1
            ),
        },
        "methods": {key: diagnostics(rows, validators) for key, rows in runs.items()},
        "bm25": sweep(first, runs["B2"], {t.task_id: t.evidence for t in evidence.tasks}),
    }


def summary(report: dict) -> str:
    first = report["first_pass"]
    count = report["tasks_per_method"]
    lines = [
        f"BIRD Mini-Dev smoke sample · {count} questions per method",
        f"B0-B5 · {first['records']} requests · {first['unique_digests']} unique digests · "
        f"{first['repeated_digests']} repeated digests",
        "Same request, different SQL on tasks " + ", ".join(first["different_sql"]),
        "",
        "Method  Drift   Reference gap   Unsupported label   Bag differs   Unresolved joins",
    ]
    for method, info in report["methods"].items():
        columns = (
            "validation_drift",
            "unavailable_references",
            "unavailable_mismatches",
            "bag_disagreements",
            "unresolved_joins",
        )
        values = [", ".join(info[name]) or "-" for name in columns]
        lines.append(
            f"{method:8}{values[0]:8}{values[1]:15}{values[2]:19}{values[3]:14}{values[4]}"
        )
    lines.extend(
        [
            "",
            f"BM25 · historical schema control matched {count}/{count} at k=12",
            "Hits  Complete evidence  Schema characters",
        ]
    )
    for trial in report["bm25"]:
        lines.append(f"{trial['k']:>4}  {trial['complete']:>17}  {trial['characters']:>17,}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Print structured diagnostics")
    args = parser.parse_args(argv)
    try:
        report = audit(ROOT)
    except AuditError as exc:
        parser.error(str(exc))
    except (OSError, ValueError, KeyError):
        parser.error("Missing or invalid smoke artifacts. Verify the checkout against Git.")
    print(json.dumps(report, indent=2) if args.json else summary(report))


if __name__ == "__main__":
    main()
