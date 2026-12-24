# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The reads behind the PLM Manager screens."""
import unittest

from tests.fake_frappe import NOW
from tests.test_eco_release_controller import ECOControllerCase


class TestManagerApi(ECOControllerCase):
    def setUp(self):
        super().setUp()
        self.frappe.roles = ["PLM Manager"]
        self.api = self.load("api.manager")
        self.frappe.tables.update({
            "User": [{"name": u, "full_name": u.title(), "enabled": 1} for u in ("asha", "kiran", "meera")],
            "PLM ECO": [], "PLM ECO Item": [], "PLM ECO Approval": [], "PLM BOM": [], "PLM BOM Line": [],
        })
        self.revisions(("P-A", "Released"), ("P-B", "Draft"))

    def preview(self, **values):
        doc = self.eco(**values)
        doc.check_permission = lambda ptype: None
        doc.title = "Thicker plate"
        self.frappe.get_doc = lambda doctype, name: doc
        return self.api.get_release_preview(doc.name)

    def test_preview_lists_what_release_will_change(self):
        result = self.preview(state="Approved")
        self.assertEqual([(c["name"], c["now"], c["after"]) for c in result["changes"]],
                         [("P-B", "Draft", "Released"), ("P-A", "Released", "Obsolete")])
        self.assertTrue(result["can_release"], result["blockers"])

    def test_preview_says_what_stops_the_release(self):
        result = self.preview(state="In Approval", decision="Pending")
        self.assertFalse(result["can_release"])
        self.assertIn({"check": "approvals", "ok": False}, result["checks"])

    def test_preview_reports_a_component_that_is_not_released(self):
        self.frappe.tables["PLM BOM"] = [{"name": "BOM-P-B", "state": "Draft"}]
        self.frappe.tables["PLM Item Revision"].append({"name": "Q-A", "state": "Draft", "part_number": "Q"})
        self.frappe.tables["PLM BOM Line"] = [
            {"parent": "BOM-P-B", "parenttype": "PLM BOM", "component_type": "PLM Item Revision",
             "component": "Q-A"}]
        doc = self.eco(state="Approved")
        doc.affected_items[0]["bom_to"] = "BOM-P-B"
        doc.check_permission, doc.title = (lambda ptype: None), "t"
        self.frappe.get_doc = lambda doctype, name: doc
        result = self.api.get_release_preview(doc.name)
        self.assertEqual(result["blockers"], ["BOM-P-B: component Q-A is not Released"])

    def test_today_lists_ready_changes_and_reviews_without_one(self):
        self.frappe.tables["PLM ECO"] = [
            {"name": "E1", "title": "a", "state": "Approved", "submitted_on": NOW, "modified": NOW},
            {"name": "E2", "title": "b", "state": "In Approval", "submitted_on": NOW, "modified": NOW}]
        self.frappe.tables["PLM ECO Item"] = [
            {"parent": "E2", "parenttype": "PLM ECO", "item_revision_to": "N-B", "bom_to": None}]
        self.frappe.tables["PLM ECO Approval"] = [
            {"parent": "E1", "parenttype": "PLM ECO", "decision": "Approved"}]
        self.frappe.tables["PLM Item Revision"] = [
            {"name": "N-B", "state": "In Review", "title": "on an ECO", "owner": "asha"},
            {"name": "F-A", "state": "In Review", "title": "first", "owner": "asha"},
            {"name": "X-A", "state": "Released", "sync_status": "Failed"}]
        today = self.api.get_today()
        self.assertEqual([(e["name"], e["approved"], e["approvals"]) for e in today["ready"]],
                         [("E1", 1, 1)])
        self.assertEqual([(r["name"], r["by"]) for r in today["in_review"]], [("F-A", "Asha")])
        self.assertEqual(today["counts"], {"ready": 1, "stuck": 0, "failed_syncs": 1})

    def test_approvers_must_hold_the_role_be_able_to_decide_and_not_be_the_author(self):
        self.frappe.tables["Has Role"] = [
            {"role": role, "parent": user, "parenttype": "User"} for role, user in
            (("Design Lead", "asha"), ("Design Lead", "kiran"), ("Design Lead", "meera"),
             ("PLM Approver", "asha"), ("PLM Approver", "kiran"))]
        doc = self.eco(state="In Approval", decision="Pending")
        doc.approvals[0].update(name="row1", approver_role="Design Lead")
        doc.requested_by = "asha"
        doc.check_permission = lambda ptype: None
        self.frappe.get_doc = lambda doctype, name: doc
        self.assertEqual(self.api.get_approvers(doc.name, "row1"),
                         [{"user": "kiran", "full_name": "Kiran"}])
        doc.approvals[0].user = "kiran"  # already holds it
        self.assertEqual(self.api.get_approvers(doc.name, "row1"), [])
        with self.assertRaises(self.frappe.ValidationError):
            self.api.get_approvers(doc.name, "nope")

    def test_schedule_leaves_out_cancelled_changes_and_dates_the_decision(self):
        self.frappe.tables["PLM ECO"] = [
            {"name": "E1", "state": "Approved", "requested_by": "asha"},
            {"name": "E2", "state": "Cancelled"}]
        self.frappe.tables["PLM ECO Approval"] = [
            {"parent": "E1", "parenttype": "PLM ECO", "decided_on": d} for d in ("2026-01-02", "2026-01-05")]
        self.assertEqual(
            [(e["name"], e["decided_on"], e["requested_by_name"]) for e in self.api.get_schedule()],
            [("E1", "2026-01-05", "Asha")])

    def test_release_sync_shows_the_eco_records_or_every_failure(self):
        self.frappe.tables["PLM Item Revision"] = [
            {"name": "P-B", "eco": "E1", "sync_status": "Synced"},
            {"name": "Z-A", "eco": "E0", "sync_status": "Failed"}]
        self.assertEqual([r["name"] for r in self.api.get_release_sync("E1")], ["P-B"])
        self.assertEqual([r["name"] for r in self.api.get_release_sync()], ["Z-A"])

    def test_other_roles_are_refused(self):
        self.frappe.roles = ["PLM Engineer"]
        for call in (self.api.get_today, self.api.get_schedule, self.api.get_release_sync):
            with self.assertRaises(self.frappe.PermissionError):
                call()


if __name__ == "__main__":
    unittest.main()
