"""Check the public demo from local files without an HTTP server or external requests."""

import argparse
from pathlib import Path


def exercise(page):
    from playwright.sync_api import expect

    def check_layout():
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    def check_result(value, status, score):
        check_layout()
        expect(page.locator("#candidate")).to_have_text(value)
        expect(page.locator("#status")).to_have_text(status)
        expect(page.locator("#score")).to_have_text("Matches " + score)

    shop = page.get_by_role("button", name="Paid revenue")
    retail = page.get_by_role("button", name="Shipping fees")
    toggle = page.locator("#switch")
    for width in (1320, 880, 390, 320):
        page.set_viewport_size({"width": width, "height": 880})
        expect(shop).to_have_attribute("aria-pressed", "true")
        expect(page.locator("#baseline")).to_have_text("50")
        check_result("140", "Regression", "3/5 → 3/5")
        expect(page.locator("#detail")).to_contain_text("See all tasks")
        toggle.press("Enter")
        expect(page.locator("#detail")).to_contain_text("See original run")
        check_result("50", "Match", "3/5 → 4/5")
        expect(page.locator("#filter")).to_have_text("+ WHERE status = 'paid'")
        expect(page.get_by_role("status")).to_contain_text("Candidate 50")
        retail.press("Space")
        expect(retail).to_have_attribute("aria-pressed", "true")
        expect(page.locator("#baseline")).to_have_text("1,000¢")
        expect(page.locator("#detail")).to_have_attribute("href", "./retail.html")
        check_result("1,500¢", "Regression", "1/1 → 0/1")
        toggle.click()
        check_result("1,000¢", "Match", "1/1 → 1/1")
        toggle.click()
        check_result("1,500¢", "Regression", "1/1 → 0/1")
        shop.click()
        check_result("50", "Match", "3/5 → 4/5")
        expect(page.locator("#detail")).to_have_attribute("href", "./studio.html")
        toggle.click()
        check_result("140", "Regression", "3/5 → 3/5")


def main():
    from playwright.sync_api import sync_playwright

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("index", type=Path)
    parser.add_argument("--channel")
    args = parser.parse_args()
    root = args.index.resolve(strict=True).parent
    permitted = {(root / name).as_uri() for name in ("styles.css", "demo.js", "favicon.svg")}
    address = args.index.resolve().as_uri()
    permitted.add(address)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=args.channel)
        page = browser.new_page()
        page.set_default_timeout(5000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("request", lambda r: errors.append(r.url) if r.url not in permitted else None)
        page.context.set_offline(True)
        page.goto(address)
        exercise(page)
        assert not errors, errors
        browser.close()
    print("Offline public demo checks passed")


if __name__ == "__main__":
    main()
