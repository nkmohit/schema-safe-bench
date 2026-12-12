"""Optional offline Studio smoke test. Requires Playwright and a local Chromium build."""

import argparse
import json
import os
import re
import signal
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory


@contextmanager
def studio(cli: Path, root: Path):
    # Redirect to a private temporary file so startup has a deadline even if
    # the CLI never produces a complete line. Never print the session token.
    log = root / "startup.txt"
    with (
        log.open("w") as stream,
        subprocess.Popen([cli, "studio", "--no-open"], stdout=stream, cwd=root) as process,
    ):
        try:
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise RuntimeError(f"Studio exited during startup (code {process.returncode})")
                match = re.search(
                    r"^http://127\.0\.0\.1:\d+/[\w-]+/$", log.read_text(), re.MULTILINE
                )
                if match:
                    yield match[0]
                    return
                time.sleep(0.1)
            raise TimeoutError("Studio did not print a loopback URL in 15 seconds")
        finally:
            if process.poll() is None:
                if os.name == "nt":
                    process.terminate()
                else:
                    process.send_signal(signal.SIGINT)
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)


def exercise(page, *, live: bool, root: Path) -> None:
    from playwright.sync_api import expect

    expect(page.locator("#workspace")).to_be_visible()
    page.set_viewport_size({"width": 390, "height": 820})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "Mobile overflow"
    page.set_viewport_size({"width": 1360, "height": 940})
    expect(page.locator("#lost")).to_have_text("1")
    page.locator("#filter").select_option("warning")
    expect(page.locator("#task")).to_have_text("names")
    page.locator("#search").fill("nothing")
    page.locator("#clear").click()
    expect(page.locator("#task")).to_have_text("paid")
    if live:
        page.locator("#restore").click()
        expect(page.locator("#export")).to_be_disabled()
    page.locator("#run").click()
    expect(page.locator("#lost")).to_have_text("0")
    expect(page.locator("#newScore")).to_have_text("80%")
    with page.expect_download() as download:
        page.locator("#export").click()
    path = root / "comparison.json"
    download.value.save_as(path)
    text = path.read_text()
    report = json.loads(text)
    assert report["regressions"] == [] and report["candidate_correct"] == 4, "Stale export"
    assert "SELECT" not in text and "Asha" not in text, "Export exposed SQL or rows"

    # A corrupt file must leave the last good comparison usable.
    bad = root / "bad.json"
    bad.write_text(json.dumps(report | {"candidate_correct": 0}) if live else "{")
    page.locator("#file").set_input_files(bad)
    expect(page.locator("#banner")).to_be_visible()
    expect(page.locator("#newScore")).to_have_text("80%")
    if live:
        # A failed rerun must not let the user export the previous green result.
        page.route(
            "**/check",
            lambda route: route.fulfill(status=409, json={"error": "Fixture changed."}),
            times=1,
        )
        page.locator("#run").click()
        expect(page.locator("#banner")).to_contain_text("Fixture changed")
        expect(page.locator("#export")).to_be_disabled()
        expect(page.locator("#saveSql")).to_be_disabled()
    path.write_text(json.dumps(report | {"suite_id": "x" * 128}))
    page.locator("#file").set_input_files(path)
    expect(page.locator("#back")).to_be_visible()
    expect(page.locator("#banner")).to_be_hidden()
    expect(page.locator("#queries")).to_be_hidden()
    page.set_viewport_size({"width": 390, "height": 820})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.set_viewport_size({"width": 1360, "height": 940})
    page.locator("#back").click()
    if live:
        expect(page.locator("#banner")).to_contain_text("Fixture changed")
        expect(page.locator("#export")).to_be_disabled()
        page.locator("#reset").click()
    page.locator("#run").click()
    expect(page.locator("#lost")).to_have_text("1")
    expect(page.locator("#export")).to_be_enabled()
    expect(page.locator("#banner")).to_be_hidden()

    report["cases"][0].update(policy="ordered", baseline_bag_match=False)
    path.write_text(json.dumps(report))
    page.locator("#file").set_input_files(path)
    expect(page.locator("#banner")).to_be_visible()
    expect(page.locator("#back")).to_be_hidden()


def exercise_snapshots(page, root: Path, cli: Path) -> None:
    """Review a saved run on two fixtures with one incomplete comparison."""
    from playwright.sync_api import expect

    fixture = root / "retail"
    subprocess.run([cli, "init", "--example", "retail", "--output", fixture], cwd=root, check=True)
    standalone = root / "comparison.html"
    report = root / "snapshots.json"
    result = subprocess.run(
        [
            cli,
            "check",
            "--suite",
            fixture / "suite.yaml",
            "--baseline",
            fixture / "baseline.json",
            "--candidate",
            fixture / "candidate.json",
            "--json",
            report,
            "--html",
            standalone,
        ],
        cwd=root,
    )
    assert result.returncode == 1
    group = json.loads(report.read_text())
    snapshots = {item["snapshot_id"]: item for item in group["snapshots"]}
    entries = [
        snapshots["single"],
        snapshots["split"],
        {"snapshot_id": "x" * 128, "error": "PRIVATE"},
    ]

    def open_group(snapshots):
        path = root / "input.json"
        path.write_text(json.dumps(group | {"snapshots": snapshots}))
        page.locator("#file").set_input_files(path)

    open_group(entries)
    expect(page.locator("#snapshots")).to_be_visible()
    expect(page.locator("#summary")).to_contain_text("1 incomplete")
    expect(page.locator("#lost")).to_have_text("1")
    expect(page.locator("#task")).to_have_text("tea-shipping")
    page.get_by_role("button", name=re.compile("single")).click()
    expect(page.locator("#lost")).to_have_text("0")
    expect(page.locator("#summary")).to_contain_text("1 regression")
    expect(page.locator("#summary")).to_contain_text("1 incomplete")
    expect(page.locator("#queries")).to_be_hidden()
    assert "PRIVATE" not in page.locator("body").inner_text()
    page.set_viewport_size({"width": 320, "height": 820})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.set_viewport_size({"width": 1360, "height": 940})
    with page.expect_download() as download:
        page.locator("#export").click()
    exported = root / "export.json"
    download.value.save_as(exported)
    entries_out = json.loads(exported.read_text())["snapshots"]
    assert len(entries_out) == 3 and entries_out[1] == snapshots["split"]
    assert "PRIVATE" not in exported.read_text() and entries_out[2]["error"]

    open_group([entries[0], entries[0]])
    expect(page.locator("#banner")).to_be_visible()
    expect(page.locator("#summary")).to_contain_text("1 incomplete")
    expect(page.locator("#lost")).to_have_text("0")
    open_group([entries[2]])
    expect(page.locator("#banner")).to_be_hidden()
    expect(page.locator("#workspace")).to_be_hidden()
    expect(page.locator("#summary")).to_contain_text("1 incomplete")
    page.locator("#back").click()
    expect(page.locator("#snapshots")).to_be_hidden()
    expect(page.locator("#lost")).to_have_text("1")

    # The standalone report must work without a demo or a server.
    page.goto(standalone.as_uri())
    expect(page.locator("#snapshots")).to_be_visible()
    expect(page.locator("#back")).to_be_hidden()
    expect(page.locator("#lost")).to_have_text("1")
    path = root / "input.json"
    path.write_text(json.dumps(snapshots["single"]["report"]))
    page.locator("#file").set_input_files(path)
    expect(page.locator("#snapshots")).to_be_hidden()
    expect(page.locator("#lost")).to_have_text("0")
    expect(page.locator("#back")).to_be_hidden()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, required=True, help="Trusted schema-safe-bench binary")
    parser.add_argument("--preview", type=Path, required=True, help="Generated Studio preview HTML")
    parser.add_argument("--channel", help="Installed browser channel, e.g. chrome")
    args = parser.parse_args()
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        parser.error("Use a Python environment with Playwright installed for this optional test.")
    cli = args.cli.resolve(strict=True)
    preview = args.preview.resolve(strict=True).as_uri()
    with TemporaryDirectory() as directory, sync_playwright() as playwright:
        root = Path(directory)
        with (
            studio(cli, root) as url,
            playwright.chromium.launch(
                channel=args.channel, headless=True, timeout=15000
            ) as browser,
        ):
            errors = []
            allowed = {
                preview,
                url,
                url + "state",
                url + "check",
                (root / "comparison.html").as_uri(),
            }

            def local_only(route):
                if route.request.url in allowed:
                    return route.continue_()
                errors.append("Unexpected request blocked")
                return route.abort()

            page = browser.new_page(
                service_workers="block", viewport={"width": 1360, "height": 940}
            )
            page.set_default_timeout(5000)
            page.context.route("**/*", local_only)
            page.on("pageerror", lambda error: errors.append(str(error)))
            for mode, target in [("preview", preview), ("live", url)]:
                print(f"Checking {mode} Studio")
                page.goto(target)
                exercise(page, live=mode == "live", root=root)
                if mode == "preview":
                    exercise_snapshots(page, root, cli)
                assert not errors, errors
            print("Studio browser checks passed")


if __name__ == "__main__":
    main()
