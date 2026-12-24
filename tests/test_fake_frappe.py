# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The shared fake must not allow what a real Document refuses."""
import unittest

from tests import fake_frappe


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
