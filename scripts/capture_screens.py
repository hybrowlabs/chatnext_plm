# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Retake the README screenshots from the bench site that scripts/bench_check.sh builds.

    ADMIN_PASSWORD=... SCREENSHOT_PASSWORD=... python capture_screens.py http://127.0.0.1:8899 OUT_DIR

The app's own pages are taken as the users that bench_check.screenshot_setup makes, the CAD viewer
as Administrator. The site holds synthetic data only. Each picture has the file name it has in docs/images/.
"""
import json
import os
import pathlib
import sys
import urllib.parse

import viewer_check as viewer

VIEWPORT = {"width": 1280, "height": 800}
# As in bench_check.py; this script cannot import the app.
VIEWER = "gate-screenshots@example.com"
ENGINEER = "gate-screenshots-engineer@example.com"
MODEL = "Demo box"
# Records of demo/synthetic.py: an assembly, its next revision and the change between them.
RELEASED, DRAFT, CHANGE = "SAMPLE-0001-B", "SAMPLE-0001-C", "Update SAMPLE-0001 to rev C"


def read_only(page, base, out):
    record = json.loads((viewer.STUDIO / "plm/studio_page/read_only_stakeholder_home"
                         / "read_only_stakeholder_home.json").read_text())
    page.goto(base + "/plm" + record["route"])
    page.get_by_role("button", name="Sign out").wait_for(timeout=viewer.MINUTE)
    page.wait_for_load_state("networkidle")
    page.screenshot(path=str(out / "persona-read-only.png"))


def open_screen(page, address, shows, model=False):
    """Open a page of the app and wait until ``shows`` is on it, and the 3D model if it has one."""
    page.goto(address)
    page.get_by_text(shows).locator("visible=true").first.wait_for(timeout=viewer.MINUTE)
    if model:
        page.locator("canvas").first.wait_for(timeout=viewer.MINUTE)
    page.wait_for_load_state("networkidle")
    refused = page.get_by_text("Could not load").locator("visible=true")
    if refused.count():
        raise AssertionError("%s: %s" % (address, refused.first.inner_text()))


def part(page, base, out):
    open_screen(page, base + "/plm/part/" + RELEASED, "SAMPLE-0001", model=True)
    page.screenshot(path=str(out / "part.png"))


def compare(page, base, out):
    open_screen(page, base + "/plm/compare/" + DRAFT, "BOM lines, quantity per unit made", model=True)
    page.screenshot(path=str(out / "bom-compare.png"))


def changes(page, base, out):
    open_screen(page, base + "/plm/changes", CHANGE)
    page.screenshot(path=str(out / "changes.png"))


def change(page, base, out):
    found = page.request.get(base + "/api/resource/PLM ECO", params={
        "filters": json.dumps({"title": CHANGE})}).json()["data"]
    if not found:
        raise AssertionError("The demo change %r is not on the site" % CHANGE)
    name = urllib.parse.quote(found[0]["name"], safe="")
    open_screen(page, base + "/plm/change/" + name, CHANGE)
    page.screenshot(path=str(out / "change.png"))


def cad(page, base, out):
    document = viewer.document_name(page.request, base, MODEL)
    viewer.check_viewer(page, base, document)
    page.wait_for_load_state("networkidle")
    page.screenshot(path=str(out / "view-cad.png"))


#: README image name to (user, password variable, function that takes it).
SHOTS = {"persona-read-only.png": (VIEWER, "SCREENSHOT_PASSWORD", read_only),
         "part.png": (ENGINEER, "SCREENSHOT_PASSWORD", part),
         "bom-compare.png": (ENGINEER, "SCREENSHOT_PASSWORD", compare),
         "changes.png": (ENGINEER, "SCREENSHOT_PASSWORD", changes),
         "change.png": (ENGINEER, "SCREENSHOT_PASSWORD", change),
         "view-cad.png": ("Administrator", "ADMIN_PASSWORD", cad)}


def sign_in(browser, base, user, password):
    """A new browser context in which ``user`` is signed in."""
    context = browser.new_context(viewport=VIEWPORT)
    login = context.request.post(base + "/api/method/login", form={"usr": user, "pwd": password})
    if not login.ok:
        raise AssertionError("Login failed with %s" % login.status)
    return context


def main(base, out):
    from playwright.sync_api import sync_playwright

    out = pathlib.Path(out)
    out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.environ.get("CHROMIUM") or None,
            args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
        for user, variable, take in SHOTS.values():
            context = sign_in(browser, base, user, os.environ[variable])
            take(context.new_page(), base, out)
            context.close()
        browser.close()
    print("screenshots written to %s" % out)


if __name__ == "__main__":
    main(*sys.argv[1:])
