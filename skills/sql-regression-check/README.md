# SQL Regression Check

Compare two versions of an application's saved SQLite predictions. Find answers
that used to match and now fail, including losses hidden by a flat overall score.
This plugin adds one skill and no background processes or network services.

Install the plugin from this repository's marketplace in Claude Code.

```text
/plugin install schema-safe-bench --marketplace nkmohit/schema-safe-bench
```

Install [SchemaSafeBench](https://github.com/nkmohit/schema-safe-bench/blob/main/docs/build-a-suite.md#install-the-cli-and-python-helper)
with Python 3.12. From Claude Code, try the following in an empty directory.

```text
/schema-safe-bench:sql-regression-check Run the synthetic shop demo and explain why both versions score 3/5.
```

For your own check, provide the suite YAML, baseline JSON and candidate JSON.
Use approved test data and keep reference SQL away from the generator. The
checker runs locally. Review your agent host's data policy before exposing
private inputs. See the [installation guide](https://github.com/nkmohit/schema-safe-bench/blob/main/docs/agent-skill.md).
