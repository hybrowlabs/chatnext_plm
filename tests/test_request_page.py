# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""The change request page: what it shows and which actions it offers."""
import sys
import types
import unittest

from tests.fake_frappe import FrappeTest


class TestGetRequest(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.roles = ["PLM Manager"]
        workflow = types.ModuleType("frappe.model.workflow")
        workflow.get_transitions = lambda doc: [
            {"action": "Approve", "allow_self_approval": 0},
            {"action": "Return to Draft", "allow_self_approval": 1}]
        sys.modules.update({"frappe.model": types.ModuleType("frappe.model"),
                            "frappe.model.workflow": workflow})
        self.frappe.tables.update({
            "PLM ECR": [{"name": "R1", "title": "Plate bends", "state": "Submitted",
                         "owner": "eng@example.com"}],
            "User": [{"name": "eng@example.com", "full_name": "Asha Rao"}]})
        self.api = self.load("api.manager")

    def tearDown(self):
        for name in ("frappe.model.workflow", "frappe.model"):
            sys.modules.pop(name, None)
        super().tearDown()

    def test_shows_the_request_and_its_author(self):
        found = self.api.get_request("R1")
        self.assertEqual((found["title"], found["by"], found["actions"]),
                         ("Plate bends", "Asha Rao", ["Approve", "Return to Draft"]))

    def test_does_not_offer_approval_of_your_own_request(self):
        self.frappe.tables["PLM ECR"][0]["owner"] = "me@example.com"
        self.assertEqual(self.api.get_request("R1")["actions"], ["Return to Draft"])

    def test_staff_may_open_it_and_suppliers_may_not(self):
        for role in ("PLM Quality Manager", "PLM Engineer", "PLM Approver"):
            self.frappe.roles = [role]
            self.assertEqual(self.api.get_request("R1")["name"], "R1")
        self.frappe.roles = ["PLM Supplier"]
        with self.assertRaises(self.frappe.PermissionError):
            self.api.get_request("R1")

    def test_needs_read_permission_on_the_request(self):
        self.frappe.denied.add(("PLM ECR", "read"))
        with self.assertRaises(self.frappe.PermissionError):
            self.api.get_request("R1")


if __name__ == "__main__":
    unittest.main()
