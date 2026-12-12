"""Compact GitHub job summaries from local check results."""

import sqlite3

from schema_safe_bench import __version__

_MAX_IDS = 20
ZERO_BASELINE = "No baseline matches. This check cannot detect a lost match."


def _changes(label: str, ids: list[str]) -> str:
    # Suite and task IDs from check_suite cannot contain backticks or newlines.
    shown = ", ".join(f"`{key}`" for key in ids[:_MAX_IDS]) or "None"
    if len(ids) > _MAX_IDS:
        shown += f" and {len(ids) - _MAX_IDS} more"
    return f"**{label} ({len(ids)})** {shown}"


def _result_lines(report: dict) -> list[str]:
    total = report["tasks"]
    baseline = report["baseline_correct"]
    candidate = report["candidate_correct"]
    lines = []
    if baseline == 0:
        lines.extend([f"> **Warning** {ZERO_BASELINE}", ""])
    lines.extend(
        [
            "| Predictions | Matches | Non-matches |",
            "| --- | ---: | ---: |",
            f"| Baseline | {baseline}/{total} | {total - baseline} |",
            f"| Candidate | {candidate}/{total} | {total - candidate} |",
            "",
            "- " + _changes("Regressions", report["regressions"]),
            "- " + _changes("Improvements", report["improvements"]),
            "",
            f"Suite SHA-256 `{report['suite_sha256']}`",
        ]
    )
    return lines


def _snapshot_lines(snapshots: list[dict]) -> list[str]:
    """Keep incomplete comparisons visible even when some snapshots pass."""
    incomplete = sum("error" in item for item in snapshots)
    lost = sum(len(item["report"]["regressions"]) for item in snapshots if "report" in item)
    label = "snapshot" if len(snapshots) == 1 else "snapshots"
    matches = "match" if lost == 1 else "matches"
    lines = [
        f"**{len(snapshots)} {label} · {incomplete} incomplete · {lost} lost {matches}**",
        "",
        "| Snapshot | Baseline | Candidate | Lost | Gained |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    changes, fingerprints = [], []
    for item in snapshots:
        name = f"`{item['snapshot_id']}`"
        if "error" in item:
            lines.append(f"| {name} | Incomplete | — | — | — |")
            changes.append(f"- {name} · Incomplete check. See the local checker output.")
            continue
        result = item["report"]
        total = result["tasks"]
        lines.append(
            f"| {name} | {result['baseline_correct']}/{total} "
            f"| {result['candidate_correct']}/{total} "
            f"| {len(result['regressions'])} | {len(result['improvements'])} |"
        )
        if result["baseline_correct"] == 0:
            changes.append(f"- {name} · **Warning** {ZERO_BASELINE}")
        for field in ("regressions", "improvements"):
            if result[field]:
                changes.append(f"- {name} · " + _changes(field.title(), result[field]))
        fingerprints.append(f"- {name} · `{result['suite_sha256']}`")
    if changes:
        lines.extend(["", *changes])
    if fingerprints:
        lines.extend(
            [
                "",
                "<details><summary>Suite SHA-256 by snapshot</summary>",
                "",
                *fingerprints,
                "",
                "</details>",
            ]
        )
    return lines


def render_summary(report: dict) -> str:
    """Render a fresh check_suite result with the current checker and SQLite versions."""
    lines = [f"### SQL regression check · `{report['suite_id']}`", ""]
    if report["format_version"] == "2":
        lines.extend(_snapshot_lines(report["snapshots"]))
    elif report["format_version"] == "1":
        lines.extend(_result_lines(report))
    else:
        raise ValueError("Unknown suite check version")
    lines.extend(["", f"SchemaSafeBench `{__version__}` · SQLite `{sqlite3.sqlite_version}`", ""])
    return "\n".join(lines)
