# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""Approval assignments follow the pending approval rows of an ECO."""
import sys
import types
import unittest
from datetime import timedelta

from tests.fake_frappe import NOW, FrappeTest, Row

PREFIX = "Approval requested: "


def approval(user=None, role="PLM Approver", decision="Pending", comment=None):
    values = {"user": user, "approver_role": role, "decision": decision, "comment": comment}
    return Row(values, as_dict=lambda: dict(values))


def eco(state, approvals, before=None):
    return Row(doctype="PLM ECO", name="ECO-1", title="Widget", state=state, approvals=approvals,
               requested_by="eng@example.com", get_doc_before_save=lambda: before)


class TestApprovalAssignments(FrappeTest):
    def setUp(self):
        super().setUp()
        self.added, self.closed, self.mail = [], [], []
        assign_to = types.ModuleType("frappe.desk.form.assign_to")
        assign_to.add = lambda args: self.added.append(sorted(args["assign_to"]))
        assign_to.set_status = lambda doctype, name, todo=None, assign_to=None, status=None, \
            ignore_permissions=False: self.closed.append((todo, assign_to, status))
        sys.modules.update({
            "frappe.desk": types.ModuleType("frappe.desk"),
            "frappe.desk.form": types.ModuleType("frappe.desk.form"),
            "frappe.desk.form.assign_to": assign_to,
        })
        self.frappe.sendmail = lambda **kwargs: self.mail.append(kwargs)
        self.frappe.utils.now_datetime = lambda: NOW
        self.frappe.utils.get_url_to_form = lambda doctype, name: "https://site/eco/" + name
        self.frappe.tables = {
            "Has Role": [{"role": "PLM Approver", "parenttype": "User", "parent": u}
                         for u in ("a@example.com", "b@example.com")],
            "User": [{"name": u, "enabled": 1} for u in ("a@example.com", "b@example.com")],
            "ToDo": [self.todo("T-A", "a@example.com"), self.todo("T-B", "b@example.com")],
        }
        self.on_update = self.load("chatnext_plm.notifications").on_eco_update

    def todo(self, name, user, description=PREFIX + "ECO-1 - Widget"):
        return {"name": name, "reference_type": "PLM ECO", "reference_name": "ECO-1",
                "allocated_to": user, "status": "Open", "description": description}

    def test_entering_approval_assigns_pending_approvers(self):
        self.on_update(eco("In Approval", [approval()], before=eco("Submitted", [approval()])))
        self.assertEqual((self.added, self.closed), ([["a@example.com", "b@example.com"]], []))

    def add_holder(self, user, *roles):
        self.frappe.tables["User"].append({"name": user, "enabled": 1})
        self.frappe.tables["Has Role"] += [{"role": r, "parenttype": "User", "parent": user}
                                           for r in roles]

    def test_only_people_who_can_decide_are_asked(self):
        # The requester cannot approve their own ECO; an engineer alone is offered no action.
        self.add_holder("eng@example.com", "PLM Approver", "PLM Engineer")
        self.add_holder("c@example.com", "PLM Engineer")
        self.add_holder("d@example.com", "PLM Engineer", "PLM Manager")
        rows = [approval(), approval(role="PLM Engineer")]
        self.on_update(eco("In Approval", rows, before=eco("Submitted", rows)))
        self.assertEqual(self.added, [["a@example.com", "b@example.com", "d@example.com"]])

    def remind(self, row):
        doc = eco("In Approval", [row])
        self.frappe.db.get_single_value = lambda doctype, field: 1
        self.frappe.get_doc = lambda doctype, name: doc
        self.frappe.tables["PLM ECO"] = [{"name": "ECO-1", "title": "Widget", "state": "In Approval",
                                          "submitted_on": NOW - timedelta(days=5), "modified": NOW}]
        self.load("chatnext_plm.notifications").remind_aging_approvals()
        return self.mail

    def test_reminder_skips_the_requester(self):
        self.add_holder("eng@example.com", "PLM Approver")
        (mail,) = self.remind(approval())
        self.assertEqual(mail["recipients"], ["a@example.com", "b@example.com"])

    def test_managers_are_reminded_when_the_named_approver_has_left(self):
        self.add_holder("m@example.com", "PLM Manager")
        self.add_holder("gone@example.com", "PLM Approver")
        self.frappe.tables["User"][-1]["enabled"] = 0
        (mail,) = self.remind(approval("gone@example.com"))
        self.assertEqual(mail["recipients"], ["m@example.com"])
        self.assertEqual(mail["subject"], "Nobody can decide the approval: ECO-1 - Widget")
        self.assertIn('href="https://site/eco/ECO-1"', mail["message"])

    def test_managers_are_reminded_when_only_the_requester_holds_the_role(self):
        self.frappe.tables["Has Role"] = []
        self.add_holder("eng@example.com", "PLM Approver")
        self.add_holder("m@example.com", "PLM Manager")
        (mail,) = self.remind(approval())
        self.assertEqual(mail["recipients"], ["m@example.com"])

    def test_no_reminder_when_there_is_no_manager_either(self):
        self.frappe.tables["Has Role"] = []
        self.assertEqual(self.remind(approval()), [])

    def test_reassignment_moves_the_assignment(self):
        before = eco("In Approval", [approval("a@example.com")])
        self.on_update(eco("In Approval", [approval("b@example.com")], before=before))
        self.assertEqual(self.added, [["b@example.com"]])
        self.assertEqual(self.closed, [("T-A", "a@example.com", "Closed")])

    def test_one_decision_closes_the_other_role_holders(self):
        before = eco("In Approval", [approval(), approval("c@example.com", "PLM Quality Manager")])
        after = eco("In Approval", [approval("a@example.com", decision="Approved"),
                                    approval("c@example.com", "PLM Quality Manager")], before=before)
        self.on_update(after)
        self.assertEqual(self.added, [])
        self.assertEqual([c[0] for c in self.closed], ["T-A", "T-B"])

    def test_leaving_approval_closes_every_approval_assignment(self):
        before = eco("In Approval", [approval()])
        self.on_update(eco("Cancelled", [approval()], before=before))
        self.assertEqual([c[0] for c in self.closed], ["T-A", "T-B"])

    def test_manual_assignments_are_left_alone(self):
        self.frappe.tables["ToDo"] = [self.todo("T-M", "a@example.com", "Please check the drawing")]
        before = eco("In Approval", [approval("a@example.com")])
        self.on_update(eco("Approved", [approval("a@example.com", decision="Approved")], before=before))
        self.assertEqual(self.closed, [])
        self.assertEqual(self.mail[0]["recipients"], ["eng@example.com"])

    def decision_mail(self, state, approvals):
        self.on_update(eco(state, approvals, before=eco("In Approval", approvals)))
        return self.mail[-1]["message"]

    def test_rejection_mail_says_who_why_and_where(self):
        message = self.decision_mail("Rejected", [
            approval("a@example.com", decision="Approved", comment="fine"),
            approval("b@example.com", "PLM Quality Manager", "Rejected", "<b>wrong</b> material\nuse steel")])
        self.assertIn("ECO-1 is now Rejected", message)
        self.assertIn("b@example.com: &lt;b&gt;wrong&lt;/b&gt; material<br>use steel", message)
        self.assertNotIn("fine", message)
        self.assertIn('href="https://site/eco/ECO-1"', message)

    def test_other_decision_mail_has_the_link_only(self):
        message = self.decision_mail("Approved", [approval("a@example.com", decision="Approved", comment="fine")])
        self.assertIn('href="https://site/eco/ECO-1"', message)
        self.assertNotIn("fine", message)

    def approve_with_manager(self, auto_release):
        self.frappe.tables["Has Role"].append(
            {"role": "PLM Manager", "parenttype": "User", "parent": "m@example.com"})
        self.frappe.tables["User"].append({"name": "m@example.com", "enabled": 1})
        self.frappe.tables["PLM ECO Type"] = [{"name": "Change", "auto_release": auto_release}]
        doc = eco("Approved", [approval("a@example.com", decision="Approved")],
                  before=eco("In Approval", [approval("a@example.com")]))
        doc.eco_type = "Change"
        self.on_update(doc)
        return [m for m in self.mail if m["recipients"] == ["m@example.com"]]

    def test_managers_are_told_an_approved_change_awaits_release(self):
        (mail,) = self.approve_with_manager(auto_release=0)
        self.assertEqual(mail["subject"], "ECO-1 is approved and waiting to be released")
        self.assertIn('href="https://site/eco/ECO-1"', mail["message"])

    def test_managers_are_not_told_when_it_releases_itself(self):
        self.assertEqual(self.approve_with_manager(auto_release=1), [])

    def test_unrelated_save_changes_nothing(self):
        same = [approval()]
        self.on_update(eco("In Approval", same, before=eco("In Approval", same)))
        self.on_update(eco("Draft", same, before=eco("Draft", same)))
        self.assertEqual((self.added, self.closed, self.mail), ([], [], []))


if __name__ == "__main__":
    unittest.main()
