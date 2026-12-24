# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""A state written directly leaves no Version row, so the timeline gets a comment."""

import pathlib
import re
import unittest

from tests.fake_frappe import FrappeTest

APP = pathlib.Path(__file__).resolve().parent.parent / "chatnext_plm"


class TestStateTimeline(FrappeTest):
    def setUp(self):
        super().setUp()
        self.extensions = self.load("extensions")
        self.frappe.tables["PLM BOM"] = [{"name": "BOM-A", "state": "Obsolete"}]
        self.frappe.get_hooks = lambda name: []

    def test_a_direct_write_is_noted_on_the_record(self):
        self.extensions.state_written("PLM BOM", "BOM-A", "Released", "Obsolete")
        self.assertEqual(self.frappe.comments, [("BOM-A", "State changed from Released to Obsolete.")])

    def test_an_unchanged_state_is_not_noted(self):
        self.extensions.state_written("PLM BOM", "BOM-A", "Obsolete", "Obsolete")
        self.assertEqual(self.frappe.comments, [])

    def test_no_direct_write_skips_the_timeline(self):
        # state_changed alone is for saved documents, which Frappe records itself.
        callers = sorted(p.name for p in APP.rglob("*.py")
                         if re.search(r"extensions\.state_changed\(", p.read_text()))
        self.assertEqual(callers, [])


if __name__ == "__main__":
    unittest.main()
