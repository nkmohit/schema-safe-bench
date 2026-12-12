# Find a missing filter in a Python application

This example uses synthetic data. Two paid orders total 50. The application
changes a rule for orders and starts including a refund worth 90. Both queries
run successfully. The check catches the change in the answer.

Use a new directory containing the unzipped files. Read `capture.py` and
`tasks.csv` before running. The application has no model or network dependency.
With SchemaSafeBench 0.5.0 installed in Python 3.12, run these commands in Bash.
For setup see the [installation guide](https://github.com/nkmohit/schema-safe-bench/blob/v0.5.0/docs/build-a-suite.md#install-the-cli-and-python-helper).

```bash
schema-safe-bench init --example shop
schema-safe-bench suite create --database shop/shop.sqlite --tasks tasks.csv --output evaluation --reviewed
cd evaluation
python ../capture.py
schema-safe-bench check --suite suite.yaml --baseline before.json --candidate after.json --html review.html --summary review.md
```

Expect **exit 1**. Open `review.html` to see the lost match on `paid`.
The CSV supplies the trusted answer and a deliberately wrong query. Setup
verifies they produce different results. The application only reads the
exported questions and writes its own predictions.

To see the check pass, run these commands from `evaluation/`. This restores
the earlier application rule without changing the previous predictions.

```bash
python - <<'PYTHON'
from pathlib import Path
from schema_safe_bench.predictions import save_predictions

def fixed(question):
    if "paid orders" in question.lower():
        return "SELECT SUM(amount) FROM orders WHERE status = 'paid'"
    if "orders" in question.lower():
        return "SELECT SUM(amount) FROM orders"
    return "ABSTAIN"

save_predictions(Path("questions.json"), Path("fixed.json"), fixed)
PYTHON
schema-safe-bench check --suite suite.yaml --baseline before.json --candidate fixed.json --html fixed.html
```

Expect **exit 0**. In your project, replace the toy rules with the two versions
of your generator. Keep the original inputs private and choose fresh output
paths. See [prediction capture](https://github.com/nkmohit/schema-safe-bench/blob/v0.5.0/docs/prediction-capture.md).
