# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The shared fake must not allow what a real Document refuses."""
import unittest

from tests import fake_frappe


class TestFakeChildRows(fake_frappe.FrappeTest):
    def test_a_child_row_is_not_subscriptable_and_writes_reach_the_fixture(self):
        self.frappe.tables["PLM ECO"] = [{"name": "E1", "approvals": [{"name": "r1"}]}]
        row = self.frappe.get_doc("PLM ECO", "E1").get("approvals")[0]
        with self.assertRaises(TypeError):
            row["name"]
        row.user = "a@example.com"
        self.assertEqual(self.frappe.tables["PLM ECO"][0]["approvals"][0]["user"], "a@example.com")


class TestFakeDocument(unittest.TestCase):
    def setUp(self):
        self.doc = fake_frappe.Doc(None, "PLM ECO", {"state": "Draft"})

    def test_a_document_is_not_subscriptable(self):
        with self.assertRaises(TypeError):
            self.doc["state"]
        with self.assertRaises(TypeError):
            self.doc["state"] = "Approved"

    def test_fields_are_read_and_written_as_attributes(self):
        self.doc.state = "Approved"
        self.assertEqual((self.doc.state, self.doc.get("state")), ("Approved", "Approved"))
