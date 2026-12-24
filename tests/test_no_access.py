# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Whoever may not use a form is told so, and gets a way home instead of its button."""
import unittest

from tests.test_change_screens import blocks, page_of

REFUSED = "options.error?.exc_type === 'PermissionError'"


def alerts(page):
    """{title: (condition, button labels)} of a page's alerts."""
    return {b["componentProps"]["title"]: (
        b.get("visibilityCondition"),
        [c["componentProps"]["label"] for c in b["componentSlots"]["actions"]["slotContent"]])
        for b in blocks(page) if b.get("componentName") == "Alert" and "actions" in b["componentSlots"]}


class TestNoAccess(unittest.TestCase):
    def test_a_refusal_is_not_offered_a_retry(self):
        for name, action in (("plm-share", "Share"), ("plm-new-part", "Create part")):
            page = page_of(name)
            found = alerts(page)
            self.assertEqual(found["You do not have access to this page."],
                             (REFUSED, ["Go to my home page"]), name)
            refusal = next(b["componentProps"] for b in blocks(page)
                           if b.get("componentName") == "Alert" and b["visibilityCondition"] == REFUSED)
            # Without a description the Alert is one line, and a phone cuts the title short.
            self.assertTrue(refusal.get("description"), name)
            self.assertEqual(found["Could not load the form."],
                             ("options.error && !(%s)" % REFUSED, ["Try again"]), name)
            button = next(b for b in blocks(page) if b.get("componentName") == "Button"
                          and b["componentProps"].get("label") == action)
            self.assertEqual(button.get("visibilityCondition"), "options.data", name)


if __name__ == "__main__":
    unittest.main()
