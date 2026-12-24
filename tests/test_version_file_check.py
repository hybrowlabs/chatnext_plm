# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""Check-in accepts the caller's own file without asking about other copies of it."""
import unittest

from tests.fake_frappe import FrappeTest, Row


class TestCheckUsable(FrappeTest):
    def test_a_copy_on_another_record_is_not_asked_about(self):
        asked = []
        files = {
            name: Row(name=name, owner="other", attached_to_doctype=doctype, attached_to_name=attached,
                      has_permission=lambda p, name=name: asked.append(name))
            for name, doctype, attached in (("item", "Item", "I1"), ("own", "PLM Document", "D1"))
        }
        module = self.load("integration.version_files")
        module.frappe.get_all = lambda *a, **k: list(files)
        module.frappe.get_doc = lambda doctype, name: files[name]
        module.check_usable("D1", "/private/files/a.glb")
        self.assertEqual(asked, [])


if __name__ == "__main__":
    unittest.main()
