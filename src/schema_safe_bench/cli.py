"""Command-line entry point."""

import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from enum import StrEnum
from itertools import combinations
from pathlib import Path
from shlex import quote
from tempfile import TemporaryDirectory
from typing import Annotated

import typer

from schema_safe_bench import __version__
from schema_safe_bench.catalog import extract_catalog, write_catalog
from schema_safe_bench.check import CheckError, check_suite
from schema_safe_bench.datasets import (
    build_manifest,
    load_bird_tasks,
    verify_bird_assets,
    write_asset_verification,
    write_manifest,
)
from schema_safe_bench.evaluation import (
    build_schema_evidence_report,
    file_sha256,
    freeze_full_evaluation,
    load_freeze_config,
    run_evaluator_compatibility,
    write_compatibility_report,
    write_schema_evidence_report,
)
from schema_safe_bench.models import ExecutionLimits
from schema_safe_bench.reporting import compare_trace_files, load_traces, write_run_comparison
from schema_safe_bench.reporting.markdown import ZERO_BASELINE, render_summary
from schema_safe_bench.retrieval import cache_cross_encoder, cache_sentence_transformer
from schema_safe_bench.runner import load_hosted_run_config, run_and_write, run_hosted_and_write
from schema_safe_bench.shop import create_shop

app = typer.Typer(
    no_args_is_help=True, help="Offline regression testing for AI-generated SQL on SQLite."
)
suite_app = typer.Typer(no_args_is_help=True, help="Build a local suite from reviewed tasks.")
app.add_typer(suite_app, name="suite")
dataset_app = typer.Typer(no_args_is_help=True, help="Inspect and prepare benchmark tasks.")
catalog_app = typer.Typer(no_args_is_help=True, help="Extract database schema catalogs.")
run_app = typer.Typer(no_args_is_help=True, help="Run versioned evaluations.")
evaluation_app = typer.Typer(no_args_is_help=True, help="Verify evaluation compatibility.")
results_app = typer.Typer(no_args_is_help=True, help="Compare and inspect benchmark results.")
retrieval_app = typer.Typer(no_args_is_help=True, help="Prepare local retrieval models.")
app.add_typer(dataset_app, name="dataset")
app.add_typer(catalog_app, name="catalog")
app.add_typer(run_app, name="run")
app.add_typer(evaluation_app, name="evaluation")
app.add_typer(results_app, name="results")
app.add_typer(retrieval_app, name="retrieval")


def _show_version(value: bool) -> None:
    if value:
        typer.echo(f"SchemaSafeBench {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool,
        typer.Option(
            "--version", callback=_show_version, is_eager=True, help="Show version and exit."
        ),
    ] = False,
) -> None:
    """Run SchemaSafeBench commands."""


class Example(StrEnum):
    shop = "shop"
    retail = "retail"


class FailOn(StrEnum):
    regression = "regression"
    never = "never"


JsonPath = Annotated[
    Path | None, typer.Option("--json", dir_okay=False, help="Write a new redacted JSON report.")
]
HtmlPath = Annotated[
    Path | None, typer.Option("--html", dir_okay=False, help="Write a new offline HTML report.")
]


@contextmanager
def _check_errors() -> Iterator[None]:
    try:
        yield
    except CheckError as exc:
        message = str(exc)
    except FileExistsError as exc:
        message = f"Output already exists: {exc.filename2 or exc.filename}"
    except OSError as exc:
        message = f"{exc.strerror}: {exc.filename}"
    except (sqlite3.Error, UnicodeError):
        message = "Check that the fixture is SQLite and input files are UTF-8."
    else:
        return
    typer.echo(f"Error: {message}", err=True)
    raise typer.Exit(code=2)


def _publish_check(
    report: dict, json_path: Path | None, html_path: Path | None, summary_path: Path | None = None
) -> None:
    paths = [p for p in (json_path, html_path, summary_path) if p is not None]
    for path in paths:
        if path.exists() or path.is_symlink():
            raise CheckError(f"Output already exists: {path}")
    try:
        resolved = {path: path.resolve() for path in paths}
        if len(resolved) != len(paths):
            raise CheckError("Reports must have separate output paths")
    except RuntimeError:
        raise CheckError("Cannot resolve report output path") from None
    for left, right in combinations(resolved.values(), 2):
        if left.is_relative_to(right) or right.is_relative_to(left):
            raise CheckError("Reports must have separate output paths")

    outputs: dict[Path, str] = {}
    if json_path:
        outputs[json_path] = json.dumps(report, indent=2) + "\n"
    if html_path:
        if report["format_version"] == "2":
            from schema_safe_bench.studio.offline import offline_page

            outputs[html_path] = offline_page(report, mode="comparison")
        else:
            from schema_safe_bench.reporting.html import render_report

            outputs[html_path] = render_report(report)
    if summary_path:
        outputs[summary_path] = render_summary(report)
    for path in resolved.values():
        path.parent.mkdir(parents=True, exist_ok=True)
    created: dict[Path, os.stat_result] = {}
    try:
        for destination, content in outputs.items():
            path = resolved[destination]
            with path.open("x", encoding="utf-8") as stream:
                created[path] = os.fstat(stream.fileno())
                stream.write(content)
    except OSError:
        # An alias on a case-insensitive volume can pass the preflight.
        # Roll back only files we created that still have the same identity.
        for path, identity in created.items():
            with suppress(OSError):
                if os.path.samestat(identity, path.lstat()):
                    path.unlink()
        raise
    for path in outputs:
        target = resolved[path] if ".." in path.parts else path
        typer.echo(f"Wrote {target}")

    if report["format_version"] == "1":
        _print_result(report)
        return

    for item in report["snapshots"]:
        name = item["snapshot_id"]
        if "error" in item:
            typer.echo(f"Snapshot {name}  Incomplete: {item['error']}")
        else:
            typer.echo(f"Snapshot {name}")
            _print_result(item["report"])


def _print_result(report: dict) -> None:
    total = report["tasks"]
    typer.echo(
        f"{report['suite_id']}  Baseline {report['baseline_correct']}/{total}"
        f"  Candidate {report['candidate_correct']}/{total}"
    )
    if report["baseline_correct"] == 0:
        typer.echo(f"Warning: {ZERO_BASELINE}")
    for case in report["cases"]:
        typer.echo(
            f"{case['task_id']} ({case['policy']})  {case['baseline']} -> "
            f"{case['candidate']}  {case['change']}"
        )
        for stage in ("baseline", "candidate"):
            if case[stage] == "match" and case[f"{stage}_bag_match"] is False:
                typer.echo(
                    f"  {stage} matches as a set but fails the duplicate-sensitive bag check."
                )
    typer.echo(f"Regressions: {', '.join(report['regressions']) or 'none'}")
    typer.echo(f"Improvements: {', '.join(report['improvements']) or 'none'}")


@app.command()
def demo(json_path: JsonPath = None, html_path: HtmlPath = None) -> None:
    """See a hidden regression on a synthetic SQLite shop without any downloads or API key."""
    with _check_errors(), TemporaryDirectory() as directory:
        root = Path(directory) / "shop"
        create_shop(root)
        report = check_suite(root / "suite.yaml", root / "baseline.json", root / "candidate.json")
        _publish_check(report, json_path, html_path)
    typer.echo("Paid revenue changed from 50 to 140 because the candidate included a refund.")
    typer.echo("Run schema-safe-bench init --example shop to inspect and edit the fixture.")


@app.command()
def studio(
    suite: Annotated[
        Path | None, typer.Option(exists=True, dir_okay=False, help="Suite YAML.")
    ] = None,
    baseline: Annotated[
        Path | None, typer.Option(exists=True, dir_okay=False, help="Baseline predictions JSON.")
    ] = None,
    candidate: Annotated[
        Path | None, typer.Option(exists=True, dir_okay=False, help="Candidate predictions JSON.")
    ] = None,
    no_open: Annotated[
        bool, typer.Option("--no-open", help="Print the URL without opening it.")
    ] = False,
) -> None:
    """Edit and rerun candidates locally. Omit all three input paths for the synthetic shop."""
    from schema_safe_bench.studio.server import serve

    with _check_errors():
        if suite is None and baseline is None and candidate is None:
            with TemporaryDirectory() as directory:
                root = Path(directory) / "shop"
                create_shop(root)
                serve(
                    root / "suite.yaml",
                    root / "baseline.json",
                    root / "candidate.json",
                    demo=True,
                    open_browser=not no_open,
                )
        elif suite is None or baseline is None or candidate is None:
            raise CheckError("Supply --suite, --baseline and --candidate together.")
        else:
            serve(suite, baseline, candidate, demo=False, open_browser=not no_open)


@suite_app.command("template")
def suite_template(
    output: Annotated[Path, typer.Option(dir_okay=False, help="New UTF-8 task CSV.")] = Path(
        "tasks.csv"
    ),
) -> None:
    """Start a task CSV with the required header."""
    from schema_safe_bench.builder import write_template

    with _check_errors():
        write_template(output)
    typer.echo(
        f"Wrote {output}. Add one row per task, then run schema-safe-bench suite create --help."
    )


@suite_app.command("create")
def suite_create(
    database: Annotated[
        Path, typer.Option(exists=True, dir_okay=False, help="Static SQLite test database to copy.")
    ],
    tasks: Annotated[Path, typer.Option(exists=True, dir_okay=False, help="Reviewed task CSV.")],
    output: Annotated[Path, typer.Option(file_okay=False, help="New private suite directory.")],
    suite_id: Annotated[str, typer.Option(help="Public identifier for this suite.")] = "local",
    reviewed: Annotated[
        bool,
        typer.Option(
            "--reviewed",
            help="I reviewed all cases and approve copying this test database.",
        ),
    ] = False,
) -> None:
    """Copy a test snapshot and verify that every counterexample gives a different answer."""
    from schema_safe_bench.builder import build_suite

    with _check_errors():
        if not reviewed:
            raise CheckError(
                "Review the references and counterexamples, then use --reviewed to "
                "approve the database copy."
            )
        count = build_suite(database, tasks, output, suite_id)
    typer.echo(
        f"Verified {count} {'case' if count == 1 else 'cases'}. Created {output / 'suite.yaml'}."
    )
    typer.echo(
        f"Generate both sets of predictions from {output / 'questions.json'}. "
        "Keep the suite and database private."
    )


@app.command()
def init(
    example: Annotated[Example, typer.Option(help="Example suite to create.")] = Example.shop,
    output: Annotated[
        Path | None,
        typer.Option(file_okay=False, help="New directory (defaults to the example name)."),
    ] = None,
) -> None:
    """Create an editable SQLite fixture, suite and two prediction files."""
    from schema_safe_bench.retail import create_retail

    output = output or Path(example.value)
    with _check_errors():
        create = create_shop if example == Example.shop else create_retail
        create(output)
    typer.echo(f"Created {example} in {output}. This example intentionally fails with exit code 1.")
    typer.echo(
        f"schema-safe-bench check --suite {quote(str(output / 'suite.yaml'))} "
        f"--baseline {quote(str(output / 'baseline.json'))} "
        f"--candidate {quote(str(output / 'candidate.json'))}"
    )


@app.command()
def check(
    suite: Annotated[
        Path,
        typer.Option(
            exists=True, dir_okay=False, help="Suite YAML with one or more local SQLite fixtures."
        ),
    ],
    baseline: Annotated[
        Path,
        typer.Option(exists=True, dir_okay=False, help="Original task ID to SQL JSON mapping."),
    ],
    candidate: Annotated[
        Path, typer.Option(exists=True, dir_okay=False, help="New task ID to SQL JSON mapping.")
    ],
    fail_on: Annotated[
        FailOn,
        typer.Option(help="Fail on any lost match or only on input errors."),
    ] = FailOn.regression,
    json_path: JsonPath = None,
    html_path: HtmlPath = None,
    summary_path: Annotated[
        Path | None,
        typer.Option("--summary", dir_okay=False, help="Write a new Markdown CI summary."),
    ] = None,
) -> None:
    """Compare saved predictions offline. Exit 0 on pass, 1 on regression, 2 on unusable input."""
    with _check_errors():
        report = check_suite(suite, baseline, candidate)
        _publish_check(report, json_path, html_path, summary_path)
    if report["format_version"] == "2":
        snapshots = report["snapshots"]
        if any("error" in item for item in snapshots):
            raise typer.Exit(code=2)
        lost = any(item["report"]["regressions"] for item in snapshots)
    else:
        lost = bool(report["regressions"])
    if lost and fail_on == FailOn.regression:
        raise typer.Exit(code=1)


@app.command()
def doctor() -> None:
    """Check that the package is installed."""
    typer.echo("SchemaSafeBench is installed.")


@dataset_app.command("inspect")
def inspect_dataset(
    tasks: Annotated[Path, typer.Option(exists=True, dir_okay=False, readable=True)],
    select_only: Annotated[bool, typer.Option(help="Keep only one-statement read queries.")] = True,
) -> None:
    """Validate and summarize a BIRD task file."""
    normalized = load_bird_tasks(tasks, select_only=select_only)
    summary = {
        "tasks": len(normalized),
        "databases": len({task.db_id for task in normalized}),
        "select_only": select_only,
    }
    typer.echo(json.dumps(summary, indent=2, sort_keys=True))


@dataset_app.command("manifest")
def create_manifest(
    tasks: Annotated[Path, typer.Option(exists=True, dir_okay=False, readable=True)],
    output: Annotated[Path, typer.Option(dir_okay=False)],
    revision: Annotated[str, typer.Option(help="Recorded upstream dataset revision.")],
    count: Annotated[int, typer.Option(min=1)] = 20,
    seed: Annotated[int, typer.Option()] = 2026,
) -> None:
    """Create a deterministic SELECT-only task manifest."""
    normalized = load_bird_tasks(tasks, select_only=True)
    manifest = build_manifest(normalized, count=count, seed=seed, dataset_revision=revision)
    write_manifest(manifest, output)
    typer.echo(f"Wrote {len(manifest.task_ids)} task IDs to {output}")


@dataset_app.command("verify")
def verify_dataset(
    tasks: Annotated[Path, typer.Option(exists=True, dir_okay=False, readable=True)],
    databases: Annotated[Path, typer.Option(exists=True, file_okay=False, readable=True)],
    manifest: Annotated[Path, typer.Option(exists=True, dir_okay=False, readable=True)],
    output: Annotated[Path, typer.Option(dir_okay=False)],
    row_limit: Annotated[int, typer.Option(min=1, max=100_000)] = 100_000,
    vm_step_budget: Annotated[int, typer.Option(min=1000)] = 10_000_000,
) -> None:
    """Verify catalogs and reference execution for a committed task manifest."""
    report = verify_bird_assets(
        tasks_path=tasks,
        databases_root=databases,
        manifest_path=manifest,
        limits=ExecutionLimits(row_limit=row_limit, vm_step_budget=vm_step_budget),
    )
    write_asset_verification(report, output)
    typer.echo(
        f"Verified {report.passed_tasks}/{report.task_count} tasks "
        f"across {report.database_count} databases"
    )
    if report.failed_tasks:
        raise typer.Exit(code=1)


@catalog_app.command("build")
def build_catalog_command(
    database: Annotated[Path, typer.Option(exists=True, dir_okay=False, readable=True)],
    output: Annotated[Path, typer.Option(dir_okay=False)],
    db_id: Annotated[str | None, typer.Option()] = None,
) -> None:
    """Extract a machine-readable SQLite schema catalog."""
    catalog = extract_catalog(database, db_id=db_id)
    write_catalog(catalog, output)
    typer.echo(f"Wrote {len(catalog.tables)} tables to {output}")


@run_app.command("smoke")
def run_smoke(
    config: Annotated[Path, typer.Option(exists=True, dir_okay=False, readable=True)],
) -> None:
    """Evaluate saved predictions using a versioned smoke configuration."""
    traces_path, summary_path = run_and_write(config)
    typer.echo(f"Wrote traces to {traces_path}")
    typer.echo(f"Wrote summary to {summary_path}")


@run_app.command("hosted")
def run_hosted(
    config: Annotated[Path, typer.Option(exists=True, dir_okay=False, readable=True)],
    replay_only: Annotated[
        bool,
        typer.Option(help="Require recorded responses and make no hosted API calls."),
    ] = False,
    output: Annotated[Path | None, typer.Option(dir_okay=False)] = None,
) -> None:
    """Generate or replay hosted responses and evaluate them through the shared pipeline."""
    traces_path, summary_path = run_hosted_and_write(
        config, replay_only=replay_only, output_path=output
    )
    typer.echo(f"Wrote traces to {traces_path}")
    typer.echo(f"Wrote summary to {summary_path}")


@retrieval_app.command("cache-model")
def cache_retrieval_model(
    config: Annotated[Path, typer.Option(exists=True, dir_okay=False, readable=True)],
) -> None:
    """Download and verify a revision-pinned local dense-retrieval model."""
    run_config = load_hosted_run_config(config)
    if run_config.method_id not in {"B3", "B4", "B5"} or not run_config.schema_context:
        raise typer.BadParameter("configuration must define a B3, B4, or B5 local-model method")
    embedding = run_config.schema_context.embedding
    if embedding is None:
        raise typer.BadParameter("retrieval configuration must define an embedding model")
    embedder = cache_sentence_transformer(embedding)
    typer.echo(
        f"Cached {embedding.model_id}@{embedding.revision} "
        f"({embedding.embedding_dimension} dimensions, sentence-transformers "
        f"{embedder.library_version})"
    )
    reranker = run_config.schema_context.reranker
    if reranker is not None:
        cross_encoder = cache_cross_encoder(reranker)
        typer.echo(
            f"Cached {reranker.model_id}@{reranker.revision} "
            f"(raw logits, sentence-transformers {cross_encoder.library_version})"
        )


@results_app.command("compare")
def compare_results_command(
    baseline: Annotated[Path, typer.Option(exists=True, dir_okay=False, readable=True)],
    treatment: Annotated[Path, typer.Option(exists=True, dir_okay=False, readable=True)],
    output: Annotated[Path, typer.Option(dir_okay=False)],
    baseline_evidence: Annotated[
        Path | None, typer.Option(exists=True, dir_okay=False, readable=True)
    ] = None,
    treatment_evidence: Annotated[
        Path | None, typer.Option(exists=True, dir_okay=False, readable=True)
    ] = None,
) -> None:
    """Compare matching tasks and verify the source digest of any supplied evidence."""
    try:
        comparison = compare_trace_files(
            baseline,
            treatment,
            baseline_evidence=baseline_evidence,
            treatment_evidence=treatment_evidence,
        )
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc
    path = write_run_comparison(comparison, output)
    typer.echo(f"Wrote paired comparison to {path}")


@results_app.command("schema-evidence")
def schema_evidence_command(
    trace: Annotated[Path, typer.Option(exists=True, dir_okay=False, readable=True)],
    tasks: Annotated[Path, typer.Option(exists=True, dir_okay=False, readable=True)],
    databases: Annotated[Path, typer.Option(exists=True, file_okay=False, readable=True)],
    output: Annotated[Path, typer.Option(dir_okay=False)],
) -> None:
    """Measure prompt-visible schema evidence after generation has completed."""
    report = build_schema_evidence_report(
        load_traces(trace),
        tasks_path=tasks,
        databases_root=databases,
        source_trace_sha256=file_sha256(trace),
    )
    path = write_schema_evidence_report(report, output)
    typer.echo(f"Wrote evaluator-only schema evidence to {path}")


@evaluation_app.command("compatibility")
def evaluator_compatibility(
    official_checkout: Annotated[Path, typer.Option(exists=True, file_okay=False)],
    tasks: Annotated[Path, typer.Option(exists=True, dir_okay=False, readable=True)],
    databases: Annotated[Path, typer.Option(exists=True, file_okay=False, readable=True)],
    manifest: Annotated[Path, typer.Option(exists=True, dir_okay=False, readable=True)],
    output: Annotated[Path, typer.Option(dir_okay=False)],
) -> None:
    """Cross-check the official BIRD EX evaluator and smoke manifest."""
    report = run_evaluator_compatibility(
        official_checkout=official_checkout,
        tasks_path=tasks,
        databases_root=databases,
        manifest_path=manifest,
    )
    write_compatibility_report(report, output)
    typer.echo(
        f"Matched {report.edge_case_matches}/{report.edge_case_count} edge cases and "
        f"{report.smoke_task_matches}/{report.smoke_task_count} smoke tasks"
    )
    if report.mismatches:
        raise typer.Exit(code=1)


@evaluation_app.command("freeze")
def freeze_evaluation(
    config: Annotated[Path, typer.Option(exists=True, dir_okay=False, readable=True)],
) -> None:
    """Regenerate the complete provider-free B0-B7 protocol freeze."""
    freeze_config = load_freeze_config(config)
    report = freeze_full_evaluation(freeze_config)
    typer.echo(
        f"{report.protocol_status}: {report.task_count} tasks, "
        f"{report.database_count} databases, ${report.projected_reservation_usd:.8f} reserved"
    )
    if report.protocol_status != "frozen":
        raise typer.Exit(code=2)


if __name__ == "__main__":
    app()
