# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""Every mail about a record links to it, with user-typed text escaped."""
import unittest

from tests.fake_frappe import NOW, FrappeTest


class TestMailLinks(FrappeTest):
    def setUp(self):
        super().setUp()
        self.mail = []
        self.frappe.sendmail = lambda **kwargs: self.mail.append(kwargs)
        self.frappe.utils.now_datetime = lambda: NOW
        self.frappe.utils.get_url_to_form = lambda doctype, name: "https://site/" + name
        self.frappe.db.get_single_value = lambda doctype, field: None
        self.module = self.load("chatnext_plm.notifications")

    def test_stale_checkout_reminder(self):
        self.frappe.tables["PLM Document"] = [{
            "name": "D1", "title": "<b>Plate</b>", "checked_out_by": "a@example.com",
            "checked_out_on": NOW.replace(year=NOW.year - 1)}]
        self.module.remind_stale_checkouts()
        (mail,) = self.mail
        self.assertIn('href="https://site/D1"', mail["message"])
        self.assertIn("&lt;b&gt;Plate&lt;/b&gt;", mail["message"])

    def test_check_out_ended(self):
        self.module.tell_holder("D1", "<i>x</i>", "a@example.com")
        (mail,) = self.mail
        self.assertIn('href="https://site/D1"', mail["message"])
        self.assertNotIn("<i>", mail["message"])

    def test_sync_gave_up(self):
        self.frappe.tables["PLM BOM"] = [{"name": "B1", "owner": "eng@example.com"}]
        self.load("sync_jobs")._notify_gave_up([("PLM BOM", "B1", "boom")])
        self.assertIn('href="https://site/B1"', self.mail[0]["message"])

    def test_cancelled_erpnext_bom(self):
        self.frappe.tables["PLM BOM"] = [{"name": "B1", "owner": "eng@example.com"}]
        self.load("integration.guards")._notify_owner("B1", "<cancelled>")
        self.assertIn('href="https://site/B1"', self.mail[0]["message"])
        self.assertIn("&lt;cancelled&gt;", self.mail[0]["message"])


if __name__ == "__main__":
    unittest.main()
