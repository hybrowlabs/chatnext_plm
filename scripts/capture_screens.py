# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Retake the README screenshots from the bench site that scripts/bench_check.sh builds.

    ADMIN_PASSWORD=... SCREENSHOT_PASSWORD=... python capture_screens.py http://127.0.0.1:8899 OUT_DIR

The read-only page is taken as the user that bench_check.screenshot_setup makes, the CAD viewer
as Administrator. The site holds synthetic data only. Each picture has the file name it has in docs/images/.
"""
import json
import os
import pathlib
import sys

import viewer_check as viewer

VIEWPORT = {"width": 1280, "height": 800}
VIEWER = "gate-screenshots@example.com"  # bench_check.SCREENSHOT_USER; this script cannot import the app
MODEL = "Demo box"  # bench_check.SCREENSHOT_MODEL


def read_only(page, base, out):
    record = json.loads((viewer.STUDIO / "plm/studio_page/read_only_stakeholder_home"
                         / "read_only_stakeholder_home.json").read_text())
    page.goto(base + "/plm" + record["route"])
    page.get_by_role("button", name="Sign out").wait_for(timeout=viewer.MINUTE)
    page.wait_for_load_state("networkidle")
    page.screenshot(path=str(out / "persona-read-only.png"))


def cad(page, base, out):
    document = viewer.document_name(page.request, base, MODEL)
    viewer.check_viewer(page, base, document)
    page.wait_for_load_state("networkidle")
    page.screenshot(path=str(out / "view-cad.png"))


#: README image name to (user, password variable, function that takes it).
SHOTS = {"persona-read-only.png": (VIEWER, "SCREENSHOT_PASSWORD", read_only),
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
