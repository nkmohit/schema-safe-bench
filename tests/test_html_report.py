"""Contract tests for the standalone regression report."""

import hashlib
import re
from base64 import b64encode
from typing import Any

import pytest

from schema_safe_bench.reporting.html import render_report


def _report() -> dict[str, Any]:
    return {
        "format_version": "1",
        "suite_id": "shop",
        "suite_sha256": "1" * 64,
        "tasks": 5,
        "baseline_correct": 3,
        "candidate_correct": 3,
        "regressions": ["paid"],
        "improvements": ["refund"],
        "cases": [
            {
                "task_id": task_id,
                "policy": rule,
                "baseline": before,
                "candidate": after,
                "change": change,
                "baseline_bag_match": old_bag,
                "candidate_bag_match": new_bag,
            }
            for task_id, rule, before, after, change, old_bag, new_bag in [
                ("count", "bag", "match", "match", "unchanged", True, True),
                ("refund", "bag", "abstained", "match", "improvement", None, True),
                ("paid", "bag", "match", "different", "regression", True, False),
                ("max", "ordered", "invalid", "execution_error", "unchanged", None, None),
                ("names", "set", "match", "match", "unchanged", True, False),
            ]
        ],
    }


def test_regressions_are_visible_without_javascript() -> None:
    report = _report()
    html = render_report(report)
    assert render_report(report) == html
    assert "<h1>1 regression despite a flat score</h1>" in html
    assert html.index(">paid<") < html.index(">refund<") < html.index(">count<")
    assert html.count("<dd>3 / 5</dd>") == 2
    assert "Status changed" in html and "Execution error" in html
    assert "Bag disagreements (1)" in html
    assert "Match → Different<strong>Rule differs" in html
    assert "Unavailable → Unavailable" in html
    assert report["cases"][0]["task_id"] == "count"


def test_report_escapes_ids_and_never_serializes_other_data() -> None:
    report = _report()
    value = '</script><img src=x onerror="alert(1)">'
    report["suite_id"] = value
    report["cases"][0].update(task_id=value, sql="sensitive query", rows=["hidden rows"])
    report["question"] = "private question"
    page = render_report(report)
    assert page.count("&lt;/script&gt;&lt;img") == 2
    assert all(
        content not in page
        for content in (value, "<img", "sensitive query", "hidden rows", "private question")
    )
    assert "default-src 'none'" in page
    assert "unsafe-inline" not in page
    for tag in ("script", "style"):
        (body,) = re.findall(f"<{tag}>(.*?)</{tag}>", page, flags=re.DOTALL)
        digest = b64encode(hashlib.sha256(body.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{digest}'" in page


def test_malformed_or_unknown_reports_do_not_render_as_passing() -> None:
    with pytest.raises(ValueError, match="version"):
        render_report({**_report(), "format_version": "2"})
    with pytest.raises(ValueError, match="one case per task"):
        render_report({**_report(), "tasks": 0})
    with pytest.raises(ValueError, match="integer"):
        render_report({**_report(), "baseline_correct": "3"})


def test_better_total_can_still_have_regressions() -> None:
    report = _report()
    report["candidate_correct"] = 4
    report["improvements"].append("max")
    report["cases"][3].update(candidate="match", candidate_bag_match=True, change="improvement")
    assert "1 regression despite a higher score" in render_report(report)
    report["regressions"] = []
    report["candidate_correct"] = 5
    report["cases"][2].update(candidate="match", candidate_bag_match=True, change="unchanged")
    assert "<h1>No regressions</h1>" in render_report(report)
