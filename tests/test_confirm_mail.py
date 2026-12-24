# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""Whoever shared a part is told when the supplier confirms it."""
import unittest

from tests.fake_frappe import FrappeTest


class TestConfirmMail(FrappeTest):
    def setUp(self):
        super().setUp()
        self.mail = []
        self.frappe.roles = ["PLM Supplier"]
        self.frappe.sendmail = lambda **kwargs: self.mail.append(kwargs)
        self.frappe.utils.now_datetime = lambda: None
        self.frappe.utils.get_url_to_form = lambda doctype, name: "https://site/" + name
        self.share = {"name": "S1", "user": "me@example.com", "owner": "buyer@example.com",
                      "item_revision": "P-1-A", "acknowledged": 0}
        self.buyer = {"name": "buyer@example.com", "enabled": 1}
        self.frappe.tables.update({
            "PLM Supplier Share": [self.share],
            "PLM Item Revision": [{"name": "P-1-A", "part_number": "P-1", "revision": "A",
                                   "state": "Released"}],
            "PLM Document Link": [{"parent": "P-1-A", "parenttype": "PLM Item Revision",
                                   "document": "D"}],
            "PLM Document": [{"name": "D", "state": "Released", "external_visible": 1,
                              "file": "/private/files/d.pdf"}],
            "User": [self.buyer]})
        self.acknowledge = self.load("api.supplier").acknowledge

    def test_the_sharer_is_told_who_confirmed_what(self):
        self.acknowledge("S1")
        self.assertEqual(self.mail[0]["recipients"], ["buyer@example.com"])
        self.assertEqual(self.mail[0]["subject"], "me@example.com confirmed P-1 revision A")
        self.assertIn("https://site/S1", self.mail[0]["message"])

    def test_a_disabled_sharer_or_the_supplier_is_not_mailed(self):
        self.buyer["enabled"] = 0
        self.acknowledge("S1")
        self.share.update(acknowledged=0, owner="me@example.com")
        self.acknowledge("S1")
        self.assertEqual(self.mail, [])

    def test_shares_created_by_administrator_mail_nobody(self):
        self.share["owner"] = "Administrator"
        self.frappe.tables["User"].append({"name": "Administrator", "enabled": 1})
        self.acknowledge("S1")
        self.assertEqual(self.mail, [])

    def test_a_site_without_mail_still_confirms(self):
        def broken(**kwargs):
            raise RuntimeError("no email account")

        self.frappe.sendmail = broken
        self.frappe.log_error = lambda **kwargs: None
        self.frappe.clear_last_message = lambda: None
        self.acknowledge("S1")
        self.assertEqual(self.share["acknowledged"], 1)


if __name__ == "__main__":
    unittest.main()
