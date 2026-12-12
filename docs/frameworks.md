# Test a change to a text-to-SQL application

[Download the framework examples](https://nkmohit.github.io/schema-safe-bench/frameworks.zip)
or open [the source and installation guide](../examples/frameworks/README.md).
Each example captures a baseline, a broken revision and a fix using a
deterministic local generator. A successful reproduction shows a loss on
`paid` followed by a restored match.

| Framework | Application boundary | Example component |
|---|---|---|
| LangChain Core | Generate a SQL string from a question dictionary | `RunnableLambda` |
| LlamaIndex Core | Generate SQL using a schema-only database | `NLSQLRetriever` in SQL-only mode |

The examples use Python 3.12 and install optional frameworks in a separate
environment. The main checker requires neither framework. No model key is
needed. Keep the trusted answer in the evaluator and review callbacks for
network access before using your own application.

For another framework, [capture predictions](prediction-capture.md) from its
generation step. Start with [a reviewed suite](build-a-suite.md) and use its
question-only export for both revisions. [Check the results](local-suites.md#use-in-ci)
in your application’s CI job.
