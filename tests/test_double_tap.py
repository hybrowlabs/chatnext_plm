# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""A second tap on a create button must not create a second record."""
import unittest

from tests.test_change_screens import page_of, scripts


class TestOneRecordPerTap(unittest.TestCase):
    def test_create_waits_for_the_first_tap(self):
        for page_name, method in (("plm-new-part", "engineer.save_part"),
                                  ("plm-add-document", "engineer.add_document")):
            page = page_of(page_name)
            create = next(s for s in scripts(page) if method in s)
            self.assertIn("if (!saving.value) { saving.value = '1'; call(", create, page_name)
            # Only a refusal frees the button: success leaves the page.
            self.assertIn(".catch((e) => { saving.value = '';", create, page_name)
            self.assertIn("saving", [v["variable_name"] for v in page["variables"]], page_name)


if __name__ == "__main__":
    unittest.main()
