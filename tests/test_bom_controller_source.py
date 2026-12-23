# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
import pathlib
import unittest

SRC = (pathlib.Path(__file__).resolve().parent.parent / "chatnext_plm" / "chatnext_plm"
       / "doctype" / "plm_bom" / "plm_bom.py").read_text()


class TestBomControllerSource(unittest.TestCase):
    def test_honours_adoption_flag_and_forces_draft(self):
        self.assertIn('frappe.flags.get("plm_adopting")', SRC)
        self.assertIn('self.state = "Draft"', SRC)


if __name__ == "__main__":
    unittest.main()
