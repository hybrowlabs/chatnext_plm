# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Approver assignments, decision mail and reminders, against a stand-in ``frappe``."""
import datetime
import sys
import types
import unittest

from tests.fake_frappe import NOW, FrappeTest, Row


class NotificationTest(FrappeTest):
    def setUp(self):
        super().setUp()
        self.assigned, self.closed, self.mail = [], [], []
        assign_to = types.ModuleType("frappe.desk.form.assign_to")
        assign_to.add = self.assigned.append
        assign_to.close_all_assignments = lambda doctype, name, **kw: self.closed.append((name, kw))
        sys.modules["frappe.desk.form.assign_to"] = assign_to
        self.frappe.sendmail = lambda **kw: self.mail.append(kw)
        self.frappe.db.get_single_value = lambda doctype, field: None
        self.frappe.tables.update({
            "Has Role": [{"role": "PLM Approver", "parenttype": "User", "parent": "ann@example.com"},
                         {"role": "PLM Approver", "parenttype": "User", "parent": "gone@example.com"}],
            "User": [{"name": "ann@example.com", "enabled": 1}, {"name": "gone@example.com", "enabled": 0}],
        })
        self.notifications = self.load("chatnext_plm.notifications")

    def eco(self, old, new):
        approval = Row(approver_role="PLM Approver", decision="Pending")
        approval.as_dict = lambda: dict(approver_role="PLM Approver", decision="Pending")
        before = Row(state=old) if old else None
        return types.SimpleNamespace(
            doctype="PLM ECO", name="ECO-1", title="New bracket", state=new, approvals=[approval],
            requested_by="eng@example.com", get_doc_before_save=lambda: before)

    def test_entering_approval_assigns_enabled_role_holders(self):
        self.notifications.on_eco_update(self.eco("Draft", "In Approval"))
        self.assertEqual([a["assign_to"] for a in self.assigned], [["ann@example.com"]])
        self.assertEqual(self.closed, [])

    def test_leaving_approval_closes_the_assignments(self):
        for state in ("Approved", "Rejected", "Cancelled"):
            del self.closed[:]
            self.notifications.on_eco_update(self.eco("In Approval", state))
            # The person deciding need not have write access to other users' ToDos.
            self.assertEqual(self.closed, [("ECO-1", {"ignore_permissions": True})], state)

    def test_saving_without_a_state_change_does_nothing(self):
        self.notifications.on_eco_update(self.eco("In Approval", "In Approval"))
        self.assertEqual((self.assigned, self.closed, self.mail), ([], [], []))

    def test_decision_is_mailed_to_the_requester(self):
        self.notifications.on_eco_update(self.eco("In Approval", "Rejected"))
        self.assertEqual(self.mail[0]["recipients"], ["eng@example.com"])

    def test_stale_checkout_reminder(self):
        self.frappe.tables["PLM Document"] = [
            {"name": "D-1", "title": "Drawing", "checked_out_by": "ann@example.com",
             "checked_out_on": NOW - datetime.timedelta(days=9)},
            {"name": "D-2", "title": "Note", "checked_out_by": "ann@example.com",
             "checked_out_on": NOW - datetime.timedelta(days=1)}]
        self.notifications.remind_stale_checkouts()
        self.assertEqual([m["reference_name"] for m in self.mail], ["D-1"])


if __name__ == "__main__":
    unittest.main()
