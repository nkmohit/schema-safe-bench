# Studio

Investigate a lost match and try a correction against a controlled SQLite fixture.
The browser uses the same checker as the CLI. A local session shows questions
and SQL, so keep the window and its URL private.

![The shop baseline and candidate both score 60 percent. Studio highlights the lost revenue match and shows the missing condition.](assets/studio.png)

For [multiple snapshots](snapshots.md), open the JSON report in Studio or open the
generated HTML directly. Select a snapshot to see its tasks. The combined report
is read-only. Use a single-database suite to edit SQL and rerun the combined check
with the updated predictions.

## Run the shop

From a [source checkout](../README.md#run-from-source), use the following command.

```bash
uv run --locked schema-safe-bench studio
```

1. Select **paid**. The candidate sums every order. The baseline sums only paid
   orders, which excludes a refund worth 90.
2. Choose **Use baseline** or add the missing filter in the candidate editor.
   Choose **Run checks**. Every task runs again. The candidate moves from 3/5
   to 4/5 and the regression count drops to zero.
3. Select **names**. The result matches as a set. The duplicate-sensitive check
   disagrees because the candidate removed a repeated name.
4. Choose **Reset query** on **paid** to restore its original candidate. Rerun
   to reproduce the failure.

## Work on your own predictions

Start from the directory containing your [suite and saved predictions](local-suites.md).
With the CLI installed, pass all three paths together.

```bash
schema-safe-bench studio --suite suite.yaml \
  --baseline before.json --candidate after.json
```

Studio opens the default browser. Add `--no-open` to print the private URL without
opening a tab. Use a trusted personal computer. Do not expose the local port or
share the URL. Stop the server with Ctrl+C, then close the tab. Closing the tab
alone leaves the process running.

- Work on a static test snapshot. Restart after changing the suite, baseline or
  database. The candidate file is read at startup. Reloading the page discards
  edits and restores the initial check.
- The browser sends candidate queries only to the local checker, up to 4 MiB
  per request. All edits across tasks run together. The server checks a
  temporary prediction file. Original inputs stay untouched.
- **Save predictions** downloads raw SQL for every task after confirmation.
  Keep that file private. **Export JSON** downloads the completed report with
  IDs, scores, outcomes and a fingerprint. Check those identifiers before sharing.
  Exports are disabled for pending edits or a failed rerun.
- **Open report** accepts a version 1 or 2 JSON comparison up to 8 MiB. It shows saved
  verdicts without running SQL. It cannot recover queries, questions or raw rows.
  For a group, **Export JSON** includes every snapshot ID and replaces detailed
  error messages with “Incomplete check”. Keep the original for diagnosis.
  Verify the source of any imported report before relying on it as CI evidence.

## Use without Python

Open the standalone Studio preview from [GitHub releases](https://github.com/nkmohit/schema-safe-bench/releases).
It includes two recorded checks on synthetic inputs. **Preview revenue fix**
switches between the actual before and after results. This file also opens saved
JSON reports locally. Editing and executing SQL require the local CLI session.

## Verify the browser workflow

With a local Chrome installation, run these commands with the locked browser group
from the project root. The preview builder requires a new output path.

```bash
uv run --locked python scripts/build_studio_preview.py results/local/studio.html
uv run --locked --group browser python scripts/test_worksheet_browser.py \
  tools/task-worksheet.html --cli .venv/bin/schema-safe-bench --channel chrome
uv run --locked --group browser python scripts/test_studio_browser.py \
  --cli .venv/bin/schema-safe-bench --preview results/local/studio.html --channel chrome
```

The quality job runs both browser checks. They exercise desktop and phone
widths, send the worksheet's synthetic CSV to the suite builder and reject
unexpected network requests. The default suite covers the
local HTTP contract and the distribution job checks the packaged page.
