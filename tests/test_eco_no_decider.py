# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Submission says which approvals no user can decide."""

import unittest

from chatnext_plm.logic import eco_logic
from tests.test_eco_release_controller import ECOControllerCase


class TestRolesWithoutDecider(unittest.TestCase):
    def test_a_holder_must_be_able_to_decide_and_not_be_an_author(self):
        users = {
            "PLM Approver": ["author@example.com", "a@example.com"],
            "Finance Lead": ["f@example.com"],
            "Design Lead": ["a@example.com"],
            "PLM Quality Manager": ["author@example.com"],
        }
        self.assertEqual(
            eco_logic.roles_without_decider(
                ["PLM Approver", "Finance Lead", "Design Lead", "PLM Quality Manager", "Nobody"],
                users, ["author@example.com", None]),
            ["Finance Lead", "PLM Quality Manager", "Nobody"])


class TestSubmitWarning(ECOControllerCase):
    def setUp(self):
        super().setUp()
        self.messages = []
        self.frappe.msgprint = lambda message, **kw: self.messages.append(message)
        self.frappe.tables["PLM ECO Type Role"] = [
            {"parent": "Change", "parenttype": "PLM ECO Type", "role": "PLM Approver"}]
        self.frappe.tables["User"] = [{"name": "a@example.com", "enabled": 1}]
        self.frappe.tables["Has Role"] = []

    def submit(self):
        doc = self.eco(state="Draft", decision="Pending")
        doc._build_approvals()
        return doc

    def test_warns_when_nobody_holds_the_approver_role(self):
        doc = self.submit()
        self.assertEqual(len(self.messages), 1)
        self.assertIn("PLM Approver", self.messages[0])
        self.assertEqual([r.approver_role for r in doc.approvals], ["PLM Approver"])

    def test_silent_when_someone_can_decide(self):
        self.frappe.tables["Has Role"] = [
            {"parent": "a@example.com", "role": "PLM Approver", "parenttype": "User"}]
        self.submit()
        self.assertEqual(self.messages, [])


if __name__ == "__main__":
    unittest.main()
