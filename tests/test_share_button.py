# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Share with Supplier is offered on a Released revision to those who can create a share."""
import shutil
import unittest

from tests.test_form_buttons import TestFormButtons


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class TestShareButton(unittest.TestCase):
    buttons = TestFormButtons.buttons

    def offered(self, state, create):
        doc = {"state": state, "part_number": "PN-1"}
        return "Share with Supplier" in self.buttons("plm_item_revision", doc=doc, create=create)

    def test_released_only_and_only_with_create_permission(self):
        self.assertTrue(self.offered("Released", True))
        self.assertFalse(self.offered("Released", False))
        self.assertFalse(self.offered("Draft", True))


if __name__ == "__main__":
    unittest.main()
