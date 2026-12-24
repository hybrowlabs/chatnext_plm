# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Browser part of scripts/bench_check.sh: the desk's CAD viewer and a 50 MB download.

    ADMIN_PASSWORD=... python viewer_check.py http://127.0.0.1:8899

Needs Playwright, and the records bench_check.cad_preview and large_cad make.
"""
import json
import os
import sys
import time

# The size bench_check.LARGE_BYTES checks in; this script cannot import the app.
LARGE_BYTES = 50000084
MINUTE = 60000


def wait_for_server(request, base, seconds=60):
    end = time.monotonic() + seconds
    while True:
        try:
            if request.get(base + "/api/method/ping").ok:
                return
        except Exception:
            if time.monotonic() >= end:
                raise
        if time.monotonic() >= end:
            raise AssertionError("The web server did not answer")
        time.sleep(1)


def document_name(request, base, title):
    found = request.get(base + "/api/resource/PLM Document",
                        params={"filters": json.dumps([["title", "=", title]])}).json()["data"]
    if len(found) != 1:
        raise AssertionError("Expected one document titled %s" % title)
    return found[0]["name"]


def check_viewer(page, base, document):
    """Open the model from the form, as a user does."""
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto("%s/desk/plm-document/%s" % (base, document))
    with page.expect_response(lambda r: "cad.download_model" in r.url, timeout=MINUTE) as model:
        page.get_by_role("button", name="View CAD").click(timeout=MINUTE)
    if not model.value.ok:
        raise AssertionError("The model download answered %s" % model.value.status)
    # The fallback viewer draws a plain canvas; three.js marks its own.
    page.locator(".modal.show canvas[data-engine]").wait_for(timeout=MINUTE)
    if errors:
        raise AssertionError("Page errors: %s" % "; ".join(errors))


def check_large_download(request, base, document):
    response = request.get(base + "/api/method/chatnext_plm.api.cad.download_model",
                           params={"document": document}, timeout=5 * MINUTE)
    if not response.ok:
        raise AssertionError("The large download answered %s" % response.status)
    size = len(response.body())
    if size != LARGE_BYTES or response.headers.get("content-length") != str(LARGE_BYTES):
        raise AssertionError("The large download gave %d bytes of %d" % (size, LARGE_BYTES))


def main(base):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.environ.get("CHROMIUM") or None,
            # WebGL without a graphics card.
            args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
        page = browser.new_page()
        wait_for_server(page.request, base)
        login = page.request.post(base + "/api/method/login", form={
            "usr": "Administrator", "pwd": os.environ["ADMIN_PASSWORD"]})
        if not login.ok:
            raise AssertionError("Login failed with %s" % login.status)
        check_viewer(page, base, document_name(page.request, base, "Gate model"))
        check_large_download(page.request, base, document_name(page.request, base, "Gate large model"))
        browser.close()
    print("viewer check PASS")


if __name__ == "__main__":
    main(sys.argv[1])
