# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The whole first hour in a browser: check the site, choose a setup, bring in data, invite two
people, and take one change through to ERPNext. Prints the clicks and seconds of each step.

    ADMIN_PASSWORD=... python first_hour_check.py http://127.0.0.1:8899

Run it through scripts/first_hour_check.sh, which makes the site. Needs Playwright.
The seconds are the machine's: a person also reads and types, so they only show a slow step.
"""
import json
import os
import re
import secrets
import sys
import time

from viewer_check import MINUTE, wait_for_server

# scripts/first_hour_site.sh makes these many; every one must become a part.
ITEMS, BOMS = 500, 50
PART = "SAMPLE-0002"  # the part of the guided first change, chatnext_plm/api/first_change.py
ENGINEER, MANAGER = "hour-engineer@example.com", "hour-manager@example.com"
PEOPLE = ((ENGINEER, "Hour Engineer", "PLM Engineer"), (MANAGER, "Hour Manager", "PLM Manager"))
SYNC_SECONDS = 180


class Walk:
    """One person's browser. Counts what they click, and refuses a page that fails."""

    def __init__(self, browser, base, user, password):
        self.base, self.clicks = base, 0
        self.page = browser.new_context(viewport={"width": 1440, "height": 900}).new_page()
        self.page.set_default_timeout(MINUTE)
        wait_for_server(self.page.request, base)
        login = self.page.request.post(base + "/api/method/login", form={"usr": user, "pwd": password})
        if not login.ok:
            raise AssertionError("Login of %s failed with %s" % (user, login.status))

    def open(self, route):
        self.page.goto(self.base + route)

    def button(self, name, within=None):
        found = (within or self.page).get_by_role("button", name=name, exact=True)
        return found.locator("visible=true").first

    def click(self, name, calls=None, within=None):
        """Press the button. With *calls*, wait until the server accepts that method."""
        self.clicks += 1
        if not calls:
            return self.button(name, within).click()
        with self.page.expect_response(lambda r: calls in r.url) as answer:
            self.button(name, within).click()
        if not answer.value.ok:
            raise AssertionError("%s answered %s: %s" % (name, answer.value.status, answer.value.text()[:500]))
        return answer.value  # its body is gone once the page moves on

    def confirm(self, name, calls):
        """Answer the question that is open."""
        dialog = self.page.get_by_role("dialog")
        dialog.wait_for()
        return self.click(name, calls, dialog)

    def fill(self, label, value):
        self.page.get_by_label(label, exact=True).locator("visible=true").first.fill(value)

    def choose(self, label, option):
        """Pick the option that starts with *option*."""
        self.clicks += 2
        self.page.get_by_label(label, exact=True).locator("visible=true").first.click()
        self.page.get_by_role("option", name=re.compile("^" + re.escape(option))).first.click()

    def sees(self, text):
        self.page.get_by_text(text).locator("visible=true").first.wait_for()


def check_site(admin):
    admin.open("/plm/admin")
    admin.click("Continue setup")
    admin.sees("Check again")
    if admin.page.get_by_text("Fix this", exact=True).count():
        raise AssertionError("The site is not ready: " + admin.page.inner_text("body")[:1500])
    admin.click("Next: choose a setup")


def choose_setup(admin):
    card = admin.page.get_by_text("Small team", exact=True).locator("xpath=ancestor::*[.//button][1]")
    admin.click("Choose", within=card)
    admin.click("Save and continue", "profiles.apply_profile")


def bring_in_data(admin):
    plan = admin.click("See what is added", "adoption_run.preview")
    plan = plan.json()["message"]
    if (plan["revisions"], plan["boms"]) != (ITEMS, BOMS):
        raise AssertionError("Expected %d parts and %d BOMs, the page offers %s" % (ITEMS, BOMS, plan))
    admin.confirm("Create parts", "adoption_run.start")
    done = "parts added: %d, BOMs added: %d" % (ITEMS, BOMS)
    end = time.monotonic() + SYNC_SECONDS
    while not admin.page.get_by_text(done).count():
        if time.monotonic() > end:
            raise AssertionError("The parts were not created: " + admin.page.inner_text("body")[:1500])
        if admin.button("Refresh").is_visible():
            admin.click("Refresh")
        admin.page.wait_for_timeout(2000)
    admin.click("Load samples")
    admin.confirm("Load samples", "samples.load_sample_data")
    admin.button("Remove samples").wait_for()
    admin.click("Next: invite people")


def invite(admin):
    for email, name, role in PEOPLE:
        admin.fill("Name", name)
        admin.fill("Email", email)
        admin.choose("What they do", role)
        admin.click("Add a person")
        admin.sees(email)
    # The new site has no outgoing email, and the button says so.
    answer = admin.click("Create users and continue", "invites.invite_people")
    answer = answer.json()["message"]
    if [row["status"] for row in answer["results"]] != ["created", "created"]:
        raise AssertionError("Not everyone was invited: %s" % json.dumps(answer))
    admin.click("Finish setup", "setup.close_setup")


def set_passwords(admin, password):
    """What each person does from the invitation, or the administrator on a site without email."""
    admin.open("/desk")
    admin.page.wait_for_function("window.frappe && window.frappe.csrf_token")
    token = admin.page.evaluate("window.frappe.csrf_token")
    for email, _, _ in PEOPLE:
        saved = admin.page.request.put(
            "%s/api/resource/User/%s" % (admin.base, email), data={"new_password": password},
            headers={"X-Frappe-CSRF-Token": token})
        if not saved.ok:
            raise AssertionError("No password for %s: %s" % (email, saved.text()[:500]))


def guided(person, button):
    """Come back to the guide, and take the step it offers."""
    person.open("/plm/first-change")
    person.click(button)


def raise_change(engineer):
    guided(engineer, "Open the part")
    engineer.click("New revision", "new_revision")
    guided(engineer, "Raise the change")
    engineer.fill("Title", "First change")
    engineer.choose("Change type", "Design Change")
    engineer.fill("Reason", "To see how a change goes")
    engineer.click("Submit for approval", "engineer.create_change")
    engineer.page.wait_for_url(re.compile("/plm/change/"))


def approve_and_release(manager):
    guided(manager, "Review the change")
    manager.click("Approve", "approver.decide")
    guided(manager, "Open the release")
    manager.click("Release now")
    manager.confirm("Release", "apply_workflow")


def see_item(admin):
    """The new revision is on the ERPNext Item, and nothing in the sync failed."""
    end = time.monotonic() + SYNC_SECONDS
    while True:
        answer = admin.page.request.get(admin.base + "/api/method/chatnext_plm.api.first_change.get_guide")
        guide = answer.json()["message"]
        if guide.get("finished"):
            break
        if time.monotonic() > end:
            raise AssertionError("The Item was not updated: %s" % json.dumps(guide)[:1500])
        admin.page.wait_for_timeout(2000)
    admin.open("/plm/first-change")
    admin.click("Open the Item")
    admin.page.wait_for_url(re.compile("/desk/item/" + PART))
    item = admin.page.request.get("%s/api/resource/Item/%s" % (admin.base, PART)).json()["data"]
    if item.get("plm_revision_label") != "B":
        raise AssertionError("The Item is at revision %s" % item.get("plm_revision_label"))


def main(base):
    from playwright.sync_api import sync_playwright

    password, rows = secrets.token_hex(16), []

    def step(title, who, run, *args):
        before, start = who.clicks, time.monotonic()
        try:
            run(who, *args)
        except Exception:
            if os.environ.get("HOUR_SHOT"):  # what the page looked like when it stopped
                who.page.screenshot(path=os.environ["HOUR_SHOT"])
            print("STOPPED at: %s, %s" % (title, who.page.url))
            raise
        rows.append((title, who.clicks - before, time.monotonic() - start))

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None)
        admin = Walk(browser, base, "Administrator", os.environ["ADMIN_PASSWORD"])
        step("Check the site", admin, check_site)
        step("Choose a setup", admin, choose_setup)
        step("Bring in data", admin, bring_in_data)
        step("Invite two people", admin, invite)
        step("Set their passwords", admin, set_passwords, password)
        engineer = Walk(browser, base, ENGINEER, password)
        step("Raise a first change", engineer, raise_change)
        manager = Walk(browser, base, MANAGER, password)
        step("Approve and release it", manager, approve_and_release)
        step("See the updated Item", admin, see_item)
        browser.close()
    print("| Step | Clicks | Machine seconds |\n| --- | --- | --- |")
    for title, clicks, seconds in rows:
        print("| %s | %d | %.0f |" % (title, clicks, seconds))
    print("first hour check PASS: %d clicks, %.0f s" % (sum(r[1] for r in rows), sum(r[2] for r in rows)))


if __name__ == "__main__":
    main(sys.argv[1])
