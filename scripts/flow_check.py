# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""End-to-end flows for scripts/bench_check.sh, clicked as the persona who does them.

    FLOW_PASSWORD=... python flow_check.py http://127.0.0.1:8899

Needs Playwright, and the records bench_flows.setup makes.
"""
import os
import sys

from viewer_check import MINUTE, wait_for_server

# Titles bench_flows.setup gives its records; this script cannot import the app.
CHANGE = "Gate flow change"
SHARED, HIDDEN = "Gate shared part", "Gate hidden part"


def sign_in(browser, base, who):
    """A page in a session of its own, so no persona borrows another's cookies."""
    page = browser.new_context().new_page()
    wait_for_server(page.request, base)
    login = page.request.post(base + "/api/method/login", form={
        "usr": "gate-%s@example.com" % who, "pwd": os.environ["FLOW_PASSWORD"]})
    if not login.ok:
        raise AssertionError("Login of the %s failed with %s" % (who, login.status))
    return page


def click(page, button, method):
    """Press *button* and wait for the server to accept the call it makes."""
    with page.expect_response(lambda r: method in r.url, timeout=MINUTE) as answer:
        page.get_by_role("button", name=button, exact=True).click(timeout=MINUTE)
    if not answer.value.ok:
        raise AssertionError("%s answered %s: %s" % (button, answer.value.status, answer.value.text()[:500]))


def approve(page, base):
    page.goto(base + "/plm/approver")
    page.get_by_text(CHANGE).first.wait_for(timeout=MINUTE)
    page.get_by_role("button", name="Review", exact=True).click()
    click(page, "Approve", "approver.decide")


def release(page, base):
    page.goto(base + "/plm/manager")
    page.get_by_text(CHANGE).first.wait_for(timeout=MINUTE)
    page.get_by_role("button", name="Check and release", exact=True).click()
    page.get_by_role("button", name="Release now", exact=True).click(timeout=MINUTE)
    click(page, "Release", "apply_workflow")  # in the dialog that asks to confirm


def supplier_view(page, base):
    """The shared part shows; nothing else does, on the page or through the API."""
    page.goto(base + "/plm/supplier")
    page.get_by_text(SHARED).first.wait_for(timeout=MINUTE)
    if page.get_by_text(HIDDEN).count():
        raise AssertionError("The supplier page shows a part that was not shared")
    for doctype in ("PLM Item Revision", "PLM ECO", "PLM BOM", "PLM Document"):
        listed = page.request.get("%s/api/resource/%s" % (base, doctype))
        if listed.status != 403:
            raise AssertionError("Listing %s answered the supplier %s" % (doctype, listed.status))


def main(base):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None)
        for who, flow in (("approver", approve), ("manager", release), ("supplier", supplier_view)):
            flow(sign_in(browser, base, who), base)
            print("%s flow PASS" % who)
        browser.close()


if __name__ == "__main__":
    main(sys.argv[1])
