# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""The impact approvers decide on is taken at submission and then kept."""

import types
import unittest

from tests import test_eco_release_controller as release


class TestImpactAtSubmission(release.ECOControllerCase):
    def setUp(self):
        super().setUp()
        self.frappe.tables["PLM ECO Type Role"] = [
            {"parent": "Change", "parenttype": "PLM ECO Type", "role": "PLM Approver"}]
        self.revisions(("P-A", "Released"), ("P-B", "Draft"))
        self.frappe.tables["PLM Item Revision"][0]["erpnext_item"] = "ITEM-1"
        self.frappe.tables["Work Order"] = [
            {"name": "WO-1", "production_item": "ITEM-1", "bom_no": "B", "status": "Not Started",
             "docstatus": 1, "qty": 10, "produced_qty": 4}]
        self.frappe.tables.update({"BOM": [], "BOM Item": [], "Bin": []})
        self.impact = self.load("chatnext_plm.impact")

    def submit(self, stored=None):
        doc = self.eco(state="Draft", decision="Pending")
        doc.impact_summary = doc._before.impact_summary = stored
        doc.state = "In Approval"
        doc.save()
        return doc

    def refresh(self, state, stored):
        row = {"name": "ECO-1", "state": state, "impact_summary": stored, "affected_items": []}
        eco = types.SimpleNamespace(**row, check_permission=lambda ptype: None,
                                    db_set=lambda *args, **kwargs: None)
        self.frappe.get_doc = lambda doctype, name: eco
        return self.impact.refresh_impact("ECO-1")

    def test_submitting_stores_the_current_impact(self):
        self.assertIn("WO-1", self.submit().impact_summary)

    def test_an_older_draft_summary_is_replaced(self):
        self.assertIn("WO-1", self.submit(stored="last week").impact_summary)

    def test_a_stored_impact_is_not_overwritten_once_submitted(self):
        for state in ("In Approval", "Approved", "Rejected"):
            with self.assertRaises(self.frappe.ValidationError, msg=state):
                self.refresh(state, "as submitted")

    def test_a_missing_impact_can_still_be_filled(self):
        self.assertTrue(self.refresh("Approved", None)["summary"])


if __name__ == "__main__":
    unittest.main()
