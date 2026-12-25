# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""#632: small differences between the engineer's and reviewer's pages and the mock-ups."""
import unittest

from tests.test_part_page import page_of
from tests.test_portal_pages import named, pages
from tests.test_studio_app import blocks


class TestSmallGaps(unittest.TestCase):
    def test_a_link_naming_a_row_starts_under_its_column_heading(self):
        found = 0
        for page in pages().values():
            for row in named(page, "ListRow"):
                for button in named({"blocks": row["children"][:1]}, "Button"):
                    found += 1
                    self.assertEqual(button["baseStyles"].get("marginLeft"), "-8px", page["route"])
        self.assertTrue(found)

    def test_every_reject_button_is_red(self):
        for name in ("plm-review", "plm-request"):
            rejects = [b for b in named(page_of(name), "Button")
                       if b["componentProps"]["label"].startswith("Reject")]
            self.assertTrue(rejects)
            for button in rejects:
                self.assertEqual(button["componentProps"].get("theme"), "red", name)

    def test_a_change_names_its_state_in_words_only_without_the_steps(self):
        page = page_of("plm-change")
        steps, = [b for b in blocks(page) if b.get("blockName") == "steps"]
        words = [b for b in named(page, "TextBlock") if "eco?.state" in b["componentProps"]["text"]]
        self.assertEqual(len(words), 1)
        off = "['Rejected', 'Cancelled'].includes(change.data?.eco?.state)"
        self.assertIn("!" + off, steps["visibilityCondition"])
        self.assertIn(off + " ?", words[0]["componentProps"]["text"])

    def test_a_lone_button_is_not_as_wide_as_the_page(self):
        # A column stretches its children, so a button straight inside one must say it does not.
        for name, label in (("plm-new-change", "Open that change"),
                            ("plm-request", "Open the change order")):
            button, = [b for b in named(page_of(name), "Button")
                       if b["componentProps"]["label"] == label]
            self.assertEqual(button["baseStyles"].get("alignSelf"), "flex-start", label)

    def test_a_review_that_did_not_load_says_so_in_an_alert(self):
        alerts = [b for b in named(page_of("plm-review"), "Alert")
                  if b.get("visibilityCondition") == "review.error"
                  and b["componentProps"]["title"].startswith("Could not load this change")]
        self.assertEqual(len(alerts), 1)


if __name__ == "__main__":
    unittest.main()
