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
    return f"- **{label} ({len(ids)})** {shown}"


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
            _changes("Regressions", report["regressions"]),
            _changes("Improvements", report["improvements"]),
            "",
            f"Suite SHA-256 `{report['suite_sha256']}`",
        ]
    )
    return lines


def render_summary(report: dict) -> str:
    """Render a fresh check_suite result with the current checker and SQLite versions."""
    if report["format_version"] != "1":
        raise ValueError("Expected suite check report version 1")
    lines = [f"### SQL regression check · `{report['suite_id']}`", ""]
    lines.extend(_result_lines(report))
    lines.extend(["", f"SchemaSafeBench `{__version__}` · SQLite `{sqlite3.sqlite_version}`", ""])
    return "\n".join(lines)
