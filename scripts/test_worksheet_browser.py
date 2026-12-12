"""Exercise the standalone worksheet in Chrome with Playwright and synthetic data."""

import argparse
import csv
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory


def verify_export(page, root, cli):
    """Pass the downloaded CSV directly to the real suite builder."""
    page.locator("#example").click()
    page.locator("#reviewed").check()
    with page.expect_download() as download:
        page.locator("#export").click()
    download.value.save_as(root / "example.csv")
    subprocess.run([cli, "init", "--example", "shop"], cwd=root, check=True)
    subprocess.run(
        [
            cli,
            "suite",
            "create",
            "--database",
            "shop/shop.sqlite",
            "--tasks",
            "example.csv",
            "--output",
            "evaluation",
            "--reviewed",
        ],
        cwd=root,
        check=True,
    )
    questions = json.loads((root / "evaluation/questions.json").read_text(encoding="utf-8"))
    assert questions == {"paid": "What is the total amount of paid orders?"}


def exercise(page, root):
    from playwright.sync_api import expect

    export = page.get_by_role("button", name="Export CSV")
    reviewed = page.get_by_role("checkbox")
    task_id = page.get_by_label("Task ID", exact=True)
    example = page.get_by_role("button", name="Load example")

    def check_width():
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    page.set_viewport_size({"width": 320, "height": 760})
    check_width()
    export.click()
    expect(task_id).to_be_focused()
    example.click()
    expect(task_id).to_have_value("paid")
    expect(reviewed).not_to_be_checked()
    export.click()
    expect(reviewed).to_be_focused()
    reviewed.check()
    page.get_by_role("button", name="Add task").click()
    task_id.fill("x" * 128)
    check_width()
    task_id.fill("bad id")
    export.click()
    expect(task_id).to_be_focused()
    task_id.fill("paid")
    export.click()
    expect(page.get_by_role("alert")).to_contain_text("unique")
    expect(task_id).to_be_focused()
    page.set_viewport_size({"width": 1250, "height": 920})
    task_id.fill("cities")
    question = 'Which "cities", including Montréal?\n<not markup>'
    reference = 'SELECT DISTINCT "city"\nFROM customers'
    counterexample = 'SELECT "city" FROM customers'
    page.get_by_label("Question", exact=True).fill(question)
    page.get_by_label("Reference SQL", exact=True).fill(reference)
    other = page.get_by_label("Counterexample SQL", exact=True)
    other.fill("x" * 20001)
    export.click()
    expect(page.get_by_role("alert")).to_contain_text("20000")
    other.fill(reference)
    export.click()
    expect(other).to_be_focused()
    other.fill(counterexample)
    reviewed.check()
    page.get_by_role("radio", name="Ordered", exact=True).check()
    expect(reviewed).not_to_be_checked()
    reviewed.check()
    page.get_by_role("button", name="Add task").click()
    export.click()
    expect(task_id).to_be_focused()
    page.get_by_role("button", name="Remove task").click()
    check_width()
    with page.expect_download() as download:
        export.click()
    assert download.value.suggested_filename == "tasks.csv"
    path = root / "tasks.csv"
    download.value.save_as(path)
    with path.open(encoding="utf-8", newline="") as stream:
        assert list(csv.reader(stream, strict=True)) == [
            ["task_id", "question", "policy", "reference_sql", "counterexample_sql"],
            [
                "paid",
                "What is the total amount of paid orders?",
                "bag",
                "SELECT SUM(amount) FROM orders WHERE status = 'paid'",
                "SELECT SUM(amount) FROM orders",
            ],
            ["cities", question, "ordered", reference, counterexample],
        ]

    page.locator("#tasks button").first.click()
    expect(reviewed).to_be_checked()
    task_id.fill("renamed")
    expect(reviewed).not_to_be_checked()
    assert page.evaluate("localStorage.length + sessionStorage.length") == 0
    page.reload()
    expect(task_id).to_have_value("")


def main():
    from playwright.sync_api import sync_playwright

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("worksheet", type=Path)
    parser.add_argument("--channel", default=None)
    parser.add_argument("--cli", type=Path, help="Run the suite builder on the example CSV.")
    args = parser.parse_args()
    address = args.worksheet.resolve(strict=True).as_uri()
    with sync_playwright() as playwright, TemporaryDirectory() as tmp:
        browser = playwright.chromium.launch(channel=args.channel)
        page = browser.new_page()
        page.set_default_timeout(3500)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("request", lambda r: errors.append(r.url) if r.url != address else None)
        page.context.set_offline(True)
        page.goto(address)
        exercise(page, Path(tmp))
        if args.cli:
            verify_export(page, Path(tmp), args.cli.resolve(strict=True))
        assert not errors, errors
        browser.close()
    print("Offline worksheet checks passed")


if __name__ == "__main__":
    main()
