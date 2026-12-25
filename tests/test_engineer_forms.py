# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""The engineer's forms follow the mock-ups: breadcrumbs, header actions, labelled fields."""
import unittest

from tests.test_part_page import page_of
from tests.test_studio_app import blocks, scripts

FORMS = ("plm-new-part", "plm-new-change", "plm-add-document", "plm-document-check-in",
         "plm-change", "plm-edit-part")
INPUTS = ("TextInput", "Textarea", "Select")


def named(name, component):
    return [b for b in blocks(page_of(name)) if b["componentName"] == component]


class TestEngineerForms(unittest.TestCase):
    def test_breadcrumbs_replace_the_back_button(self):
        for name in FORMS:
            self.assertEqual(len(named(name, "Breadcrumbs")), 1, name)
            self.assertNotIn("window.history.back()", " ".join(scripts(page_of(name))), name)

    def test_every_field_has_its_own_label(self):
        for name in FORMS:
            for block in blocks(page_of(name)):
                if block["componentName"] in INPUTS:
                    self.assertTrue(block["componentProps"].get("label"), name)

    def test_the_change_page_shows_its_steps_and_what_it_waits_for(self):
        steps, = [b for b in blocks(page_of("plm-change")) if b.get("blockName") == "steps"]
        self.assertEqual(list(dict.fromkeys(b["componentProps"]["label"] for b in steps["children"])),
                         ["Draft", "In Approval", "Approved", "Released"])
        self.assertIn("Waiting for approvals",
                      " ".join(b["componentProps"]["title"] for b in named("plm-change", "Alert")))


if __name__ == "__main__":
    unittest.main()
