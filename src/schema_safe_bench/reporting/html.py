"""Render a redacted suite check as a standalone, progressively enhanced HTML report."""

import hashlib
from base64 import b64encode
from collections import Counter
from html import escape
from typing import Any

_OUTCOMES = {
    "match": "Match",
    "different": "Different",
    "invalid": "Invalid SQL",
    "abstained": "Abstained",
    "execution_error": "Execution error",
}
_CHANGES = {
    "regression": "Regression",
    "improvement": "Improvement",
    "changed": "Status changed",
    "unchanged": "Unchanged",
}
_POLICIES = {"bag": "Bag", "set": "Set", "ordered": "Ordered"}
_BAG = {True: "Match", False: "Different", None: "Unavailable"}


def _change(case: dict[str, Any]) -> str:
    # Correctness can stay the same while the failure mode changes.
    if case["change"] == "unchanged" and case["baseline"] != case["candidate"]:
        return "changed"
    return case["change"]


def _disagrees(case: dict[str, Any]) -> bool:
    return any(
        case[side + "_bag_match"] is not None
        and case[side + "_bag_match"] != (case[side] == "match")
        for side in ("baseline", "candidate")
    )


def _row(case: dict[str, Any]) -> str:
    change = _change(case)
    label = _CHANGES[change]
    flag = " flag" if _disagrees(case) else ""
    warning = "<strong>Rule differs</strong>" if flag else ""
    before, after = (_BAG[case[key + "_bag_match"]] for key in ("baseline", "candidate"))
    return f"""<tr class="{change}{flag}">
<th scope="row"><bdi>{escape(case["task_id"])}</bdi></th>
<td data-label="Change"><span>{label}</span></td>
<td data-label="Rule">{_POLICIES[case["policy"]]}</td>
<td data-label="Baseline">{_OUTCOMES[case["baseline"]]}</td>
<td data-label="Candidate">{_OUTCOMES[case["candidate"]]}</td>
<td data-label="Bag check"><div>{before} → {after}{warning}</div></td></tr>"""


def _hash(content: str) -> str:
    return b64encode(hashlib.sha256(content.encode()).digest()).decode()


def render_report(report: dict[str, Any]) -> str:
    """Return an offline report for a v1 check. Only suite and case IDs carry user text."""
    if report["format_version"] != "1":
        raise ValueError("Expected suite check report version 1")
    cases = report["cases"]
    total = len(cases)
    if not total or total != report["tasks"]:
        raise ValueError("Expected one case per task in a non-empty suite")
    counts = Counter(map(_change, cases))
    lost = counts["regression"]
    gained = counts["improvement"]
    flagged = sum(map(_disagrees, cases))
    baseline = report["baseline_correct"]
    candidate = report["candidate_correct"]
    if not isinstance(baseline, int) or not isinstance(candidate, int):
        raise ValueError("Expected integer match counts")
    headline = "No regressions"
    if lost:
        headline = f"{lost} regression{'s' if lost != 1 else ''}"
        if candidate == baseline:
            headline += " despite a flat score"
        elif candidate > baseline:
            headline += " despite a higher score"
    rows = "\n".join(_row(case) for case in sorted(cases, key=_rank))
    return f"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none';
form-action 'none'; style-src 'sha256-{_hash(_STYLE)}'; script-src 'sha256-{_hash(_SCRIPT)}'">
<title>SchemaSafeBench · {headline}</title>
<style>{_STYLE}</style></head>
<body><main>
<header>SchemaSafeBench <span>SQL regression report</span></header>
<p class="suite">Suite <bdi>{escape(report["suite_id"])}</bdi></p>
<h1>{headline}</h1>
<dl>
<div><dt>Baseline matches</dt><dd>{baseline} / {total}</dd></div>
<div><dt>Candidate matches</dt><dd>{candidate} / {total}</dd></div>
<div class="regression"><dt>Regressions</dt><dd>{lost}</dd></div>
<div class="improvement"><dt>Improvements</dt><dd>{gained}</dd></div>
</dl>
<section aria-labelledby="cases">
<h2 id="cases">Task outcomes</h2>
<div id="controls" hidden>
<label>Show
<select id="filter">
<option value="">All tasks ({total})</option>
<option value="regression">Regressions ({lost})</option>
<option value="improvement">Improvements ({gained})</option>
<option value="changed">Status changes ({counts["changed"]})</option>
<option value="flag">Bag disagreements ({flagged})</option>
</select></label>
<label>Find task <input type="search" id="search" placeholder="Task ID"></label>
<button type="button" id="reset">Reset</button>
</div>
<p id="count" role="status"></p>
<table aria-labelledby="cases">
<thead><tr><th scope="col">Task ID</th><th scope="col">Change</th>
<th scope="col">Rule</th><th scope="col">Baseline</th><th scope="col">Candidate</th>
<th scope="col">Bag check</th></tr></thead>
<tbody>{rows}</tbody></table>
<p>The bag check shows baseline → candidate. Highlighted results disagree with the task rule.</p>
<details><summary>How to read the results</summary>
<p>A regression loses a match. An improvement gains one. A status change means
the task failed both times for different reasons.</p>
<p>Set ignores duplicate rows and order. Bag counts duplicates and checks column counts.
Ordered also requires rows in the expected sequence. Only the task rule affects the score.</p>
<p>Unavailable means the query produced no comparable result.</p></details>
</section>
<footer>Suite SHA-256 <code>{escape(report["suite_sha256"])}</code>
<p>Review IDs before sharing. SQL, questions and rows are omitted.</p>
</footer></main>
<script>{_SCRIPT}</script></body></html>"""


def _rank(case: dict[str, Any]) -> int:
    change = _change(case)
    if change == "unchanged" and not _disagrees(case):
        return 3
    return {"regression": 0, "improvement": 1}.get(change, 2)


_SCRIPT = """
const filter = document.getElementById('filter');
const search = document.getElementById('search');
const rows = document.querySelectorAll('tbody tr');
function update() {
  const term = search.value.trim().toLowerCase();
  let visible = 0;
  for (const row of rows) {
    const match = !filter.value || row.classList.contains(filter.value);
    row.hidden = !match || !row.cells[0].textContent.toLowerCase().includes(term);
    if (!row.hidden) visible++;
  }
  document.getElementById('count').textContent = visible
    ? `Showing ${visible} of ${rows.length}` : 'No matching tasks. Try resetting the filters.';
}
filter.addEventListener('change', update);
search.addEventListener('input', update);
document.getElementById('reset').addEventListener('click', () => {
  filter.value = search.value = '';
  update();
  search.focus();
});
document.getElementById('controls').hidden = false;
update();
"""

_STYLE = """
* {box-sizing:border-box}
[hidden] {display:none!important}
body {background:#f5f6f3;color:#19343a;margin:0;font:16px/1.5 system-ui,sans-serif}
main {max-width:1150px;padding:32px;margin:auto;overflow-wrap:anywhere}
header {font-weight:750;color:#006255;border-bottom:1px solid #c8d4d1;padding-bottom:18px}
header span {float:right;color:#445b61;font-weight:500}
h1,h2,dd {letter-spacing:-.035em;line-height:1.15;margin:0}
h1 {font-size:clamp(28px,4.3vw,48px)}
p,footer,dt {font-size:14px;color:#445b61}
.suite {margin:28px 0 6px}
bdi,code {font:600 14px/1.5 ui-monospace,monospace}
dl {display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:24px 0}
dl div,section {border:1px solid #d7dfdc;border-radius:12px;background:white;padding:20px}
dd {font-size:30px;font-weight:700;margin-top:6px}
.regression span,.regression dd {color:#962e12}
.improvement span,.improvement dd {color:#00604e}
#controls,label {display:flex;flex-wrap:wrap;align-items:center;gap:10px}
#controls {margin-top:18px}
label,button,summary {font-size:14px;font-weight:600}
select,input,button {padding:9px;border:1px solid #889b9c;border-radius:6px;
  background:white;color:inherit;font-size:16px;min-width:0;max-width:100%}
button {background:#19434a;color:white;padding-inline:16px}
button,select,summary {cursor:pointer}
:focus-visible {outline:3px solid #1c76c1;outline-offset:3px}
table {width:100%;border-collapse:collapse;font-size:14px}
td,th {padding:12px 8px;text-align:left;border-bottom:1px solid #d7dfdc}
thead {background:#edf2f0}
tbody th {width:18%}
td span {display:inline-block;border-radius:5px;padding:3px 7px;background:#eef1f2}
.regression span {background:#ffe2d6;font-weight:700}
.improvement span {background:#d3f5e8;font-weight:700}
.flag td:last-child {background:#fff1c5;color:#714900}
strong {display:block;font-size:13px}
footer {padding:20px 0}
@media screen and (max-width:820px) {
  main {padding:16px}
  header span {display:block;float:none}
  dl {grid-template-columns:1fr 1fr}
  dl div,section {padding:14px}
  label {width:100%;display:grid;grid-template-columns:78px 1fr}
  table,tbody,tr,td,th {display:block}
  thead {position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
  tbody th {width:100%;background:#edf2f0}
  td {display:flex;justify-content:space-between;gap:6px;text-align:right;padding:8px}
  td:before {content:attr(data-label);font-weight:600}
  tr {margin-bottom:14px}
}
@media print {
  #controls,#count {display:none}
  tr[hidden] {display:table-row!important}
  tr {break-inside:avoid}
}
"""
