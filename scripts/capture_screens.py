# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Retake the README screenshots from the bench site that scripts/bench_check.sh builds.

    ADMIN_PASSWORD=... python capture_screens.py http://127.0.0.1:8899 OUT_DIR

The site holds synthetic data only. Each picture has the file name it has in docs/images/.
"""
import json
import os
import pathlib
import sys

import viewer_check as viewer

VIEWPORT = {"width": 1280, "height": 800}


def read_only(page, base, out):
    record = json.loads((viewer.STUDIO / "plm/studio_page/read_only_stakeholder_home"
                         / "read_only_stakeholder_home.json").read_text())
    page.goto(base + "/plm" + record["route"])
    page.get_by_role("button", name="Sign out").wait_for(timeout=viewer.MINUTE)
    page.wait_for_load_state("networkidle")
    page.screenshot(path=str(out / "persona-read-only.png"))


def cad(page, base, out):
    document = viewer.document_name(page.request, base, "Gate model")
    viewer.check_viewer(page, base, document)
    page.wait_for_load_state("networkidle")
    page.screenshot(path=str(out / "view-cad.png"))


#: README image name to the function that takes it.
SHOTS = {"persona-read-only.png": read_only, "view-cad.png": cad}


def main(base, out):
    from playwright.sync_api import sync_playwright

    out = pathlib.Path(out)
    out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.environ.get("CHROMIUM") or None,
            args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
        context = browser.new_context(viewport=VIEWPORT)
        login = context.request.post(base + "/api/method/login", form={
            "usr": "Administrator", "pwd": os.environ["ADMIN_PASSWORD"]})
        if not login.ok:
            raise AssertionError("Login failed with %s" % login.status)
        for take in SHOTS.values():
            take(context.new_page(), base, out)
        browser.close()
    print("screenshots written to %s" % out)


if __name__ == "__main__":
    main(*sys.argv[1:])
