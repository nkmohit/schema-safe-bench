# Save predictions from your application

Capture the SQL your application actually returns before and after a change.
Use the same questions for both runs. Keep reference queries in the evaluator.

## Try an offline application

With SchemaSafeBench 0.5.0 or later installed in Python 3.12, follow
[Build a suite](build-a-suite.md) through the paid orders example. In the
generated `evaluation/` directory, save this code as `capture.py`. Run the following
commands from inside `evaluation/`.

```python
from pathlib import Path

from schema_safe_bench.predictions import save_predictions


def before(question: str) -> str:
    if "paid orders" in question.lower():
        return "SELECT SUM(amount) FROM orders WHERE status = 'paid'"
    return "ABSTAIN"


def after(question: str) -> str:
    # A broader rule now catches the paid orders question too.
    if "orders" in question.lower():
        return "SELECT SUM(amount) FROM orders"
    return "ABSTAIN"


questions = Path("questions.json")
save_predictions(questions, Path("before.json"), before)
save_predictions(questions, Path("after.json"), after)
```

Run the application and check the saved predictions.

```bash
python capture.py
schema-safe-bench check --suite suite.yaml \
  --baseline before.json --candidate after.json --html capture.html
```

Expect **exit 1**. The broader rule matches “What is the total amount of paid
orders?” but drops the paid filter. Open `capture.html` to inspect the lost
match on `paid`. To verify a fix, handle paid orders first, capture the revised
function to a fresh file and compare it against the original `before.json`.

## Connect your generator

- Pass a synchronous Python function taking one question and returning a SQL
  string or `ABSTAIN`. Use your application's normal schema context. Keep
  the suite, counterexamples, reports and references away from generation.
- Use the reviewed `questions.json` export. It maps task IDs to question strings.
  The helper validates the whole input before calling the function in file
  order. Only the question reaches the callback. Check question contents
  yourself before using a provider. Your function controls network access,
  costs and logging.
- Capture once per application revision. A failed callback or an empty response
  raises `CheckError` and stops the run. Calls already made cannot be undone.
  The helper keeps malformed SQL for the evaluator to score.
- Choose fresh private paths for the raw SQL files. The helper publishes a complete
  file using a hard link on the destination filesystem. Existing paths raise
  `FileExistsError`. Other filesystem errors raise `OSError`. Keep outputs
  outside version control.
