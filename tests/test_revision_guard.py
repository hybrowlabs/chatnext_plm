# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The read-only guard must not block the workflow's own state changes."""
import sys
import types
import unittest

from tests.fake_frappe import FrappeTest, Row

FIELDS = [("state", "Select"), ("title", "Data")]


class TestRevisionGuard(FrappeTest):
    def setUp(self):
        super().setUp()
        model = types.ModuleType("frappe.model")
        document = types.ModuleType("frappe.model.document")
        document.Document = type("Document", (), {})
        naming = types.ModuleType("frappe.model.naming")
        naming.make_autoname = lambda series: series
        sys.modules.update({"frappe.model": model, "frappe.model.document": document,
                            "frappe.model.naming": naming})
        self.module = self.load("chatnext_plm.doctype.plm_item_revision.plm_item_revision")

    def guard(self, before_state, state, title="Bracket"):
        doc = self.module.PLMItemRevision()
        doc.__dict__.update(state=state, title=title, stock_uom="Nos", documents=[])
        doc.meta = types.SimpleNamespace(
            fields=[types.SimpleNamespace(fieldname=f, fieldtype=t) for f, t in FIELDS],
            get_label=lambda f: f)
        doc.get = lambda k: doc.__dict__.get(k)
        doc.set = lambda k, v: doc.__dict__.__setitem__(k, v)
        before = Row(state=before_state, title="Bracket", stock_uom="Nos", documents=[])
        doc._guard(before)

    def test_workflow_can_leave_a_read_only_state(self):
        for before, after in (("In Review", "Released"), ("In Review", "Draft"),
                              ("In Review", "Cancelled"), ("Released", "Obsolete")):
            with self.subTest(before=before, after=after):
                self.guard(before, after)

    def test_content_stays_read_only_during_a_state_change(self):
        with self.assertRaises(Exception):
            self.guard("In Review", "Released", title="Changed")


if __name__ == "__main__":
    unittest.main()
