# Check a SQL change from your coding agent

Use [SQL Regression Check](../skills/sql-regression-check/SKILL.md) when you have
saved predictions from two versions of a text-to-SQL application. The agent runs
SchemaSafeBench locally, identifies lost matches and explains what to investigate.

The skill is a set of instructions for an agent with a local shell. It works with
the installed CLI or [uv](https://docs.astral.sh/uv/) and the published 0.5.0
wheel. The first download needs network access. For offline checks, make the
installed CLI available on the agent's `PATH` in advance.

## Install through the Claude Code marketplace

The public repository hosts a free marketplace. The plugin contains the
same skill instructions as the ZIP, plus its own manifest and Studio icon.
From the target project directory, run these commands with a current Claude
Code CLI. The marketplace is registered in your user settings. The plugin is
enabled only for this local project.

```bash
claude plugin marketplace add nkmohit/schema-safe-bench
claude plugin install schema-safe-bench@schemasafebench --scope local
claude plugin details schema-safe-bench@schemasafebench
```

In a fresh Claude Code session, use the namespaced command below in place of
`$sql-regression-check` in the example prompts.

```text
/schema-safe-bench:sql-regression-check Compare before.json and after.json with suite.yaml. Report any lost matches.
```

To remove this installation, run the commands below. Skip the second command
if you still use this marketplace in other projects.

```bash
claude plugin uninstall schema-safe-bench@schemasafebench --scope local
claude plugin marketplace remove schemasafebench
```

The plugin needs a trusted CLI installation to run checks. It does not install
Python or run any startup hooks. To verify the plugin from this repository,
run `claude plugin validate .claude-plugin/marketplace.json --strict` and
`claude plugin validate skills/sql-regression-check --profile directory --strict`.

## Install in one project

[Download the skill ZIP](https://github.com/nkmohit/schema-safe-bench/releases/download/v0.5.0/sql-regression-check.zip)
and save it as `dist/sql-regression-check.zip` in your current directory.
You can verify it against the SHA256SUMS file in the same release.

Alternatively, build the archive from a checkout. This command requires a new file.

```bash
python3 scripts/package_skill.py dist/sql-regression-check.zip
```

To make the skill available to Codex in a separate project, set `project` to
the project root. The commands create a new skill directory and leave any
existing installation alone.

```bash
project=/path/to/your/project
parent="$project/.agents/skills"
target="$parent/sql-regression-check"
test -d "$project" && mkdir -p "$parent" && mkdir "$target" &&
  python3 -m zipfile -e dist/sql-regression-check.zip "$target"
```

Open a fresh agent session in that project and invoke `$sql-regression-check`.
For other hosts that read Agent Skills, use the same folder in the host's skills
directory. The ZIP contains the instructions, optional interface metadata and
the MIT license. It carries no executable code, fixtures or credentials.

## Try the workflow

> Use $sql-regression-check to run the synthetic shop demo. Explain why the two
> scores are identical and identify the lost match. Save an HTML report.

Expect **3/5 on both sides**. The candidate includes refunded orders in paid
revenue while fixing refund counting. The demo exits 0. Running the actual
`check` command on the editable shop instead exits 1 for that lost match.

For your own data, prepare a [local suite](local-suites.md) with a controlled
SQLite snapshot. Substitute your paths in this request.

> Use $sql-regression-check with evaluation/suite.yaml. Compare the saved
> predictions in evaluation/before.json against evaluation/after.json.
> Treat before.json as the baseline. Explain which tasks regressed, distinguish
> duplicate warnings from real failures, and leave both input files untouched.

The skill asks the agent to preserve the checker's exit status and use new output
paths. Exit 2 means the comparison is incomplete. A clean check only establishes
that this fixture lost no baseline matches.

## Start with a test database

> Use $sql-regression-check to help me prepare a new suite for my local SQLite
> test snapshot. I still need to review the reference queries. Show what to
> prepare and wait for review before copying any data.

The [task worksheet](build-a-suite.md#create-cases-in-a-browser) is an offline
way to prepare the CSV. Use [prediction capture](prediction-capture.md) in your
application to keep reference SQL separate from generation.

## Check several snapshots

> Use $sql-regression-check to run the synthetic retail example. Compare the
> same predictions on both snapshots, identify which one lost a match and
> save a Markdown summary. Leave the inputs unchanged.

The [retail example](../examples/retail/README.md) runs with `init --example retail`
and one `check` command. Expect exit 1 and a loss on `split` only. For your own
[named snapshots](snapshots.md), the agent should separate completed losses
from incomplete comparisons and flag any baseline with zero matches.

## Data boundaries

SchemaSafeBench needs no hosted model or API key to score files. Your agent host
has its own data policies and may send context to its provider. Use an environment
approved for your inputs. Start with synthetic data when trying a new host.
Review report IDs and the suite fingerprint before sharing. Keep raw SQL and
database contents private.
