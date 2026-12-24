# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""The creator of a part revision or BOM is told when someone else releases it."""
import unittest

from tests.fake_frappe import FrappeTest, Row


class TestReleaseMail(FrappeTest):
    def setUp(self):
        super().setUp()
        self.mail = []
        self.frappe.sendmail = lambda **kwargs: self.mail.append(kwargs)
        self.frappe.utils.get_url_to_form = lambda doctype, name: "https://site/" + name
        self.frappe.session.user = "boss@example.com"
        self.frappe.tables = {
            "PLM Item Revision": [], "PLM Supplier Share": [], "Has Role": [],
            "User": [{"name": "eng@example.com", "enabled": 1},
                     {"name": "gone@example.com", "enabled": 0}]}
        notifications = self.load("chatnext_plm.notifications")
        self.on_update = notifications.on_revision_update
        self.on_bom_update = notifications.on_bom_update

    def release(self, owner="eng@example.com", before="In Review", state="Released"):
        old = None if before is None else Row(state=before)
        self.on_update(Row(doctype="PLM Item Revision", name="P-1-A", owner=owner, state=state,
                           get_doc_before_save=lambda: old))

    def test_the_owner_is_told_with_a_link(self):
        self.release()
        (mail,) = self.mail
        self.assertEqual(mail["recipients"], ["eng@example.com"])
        self.assertEqual(mail["subject"], "P-1-A has been released by boss@example.com")
        self.assertIn("https://site/P-1-A", mail["message"])

    def test_only_a_release_of_an_existing_revision_mails(self):
        self.release(before="Released")
        self.release(state="In Review", before="Draft")
        self.release(before=None)  # adopted or imported as Released
        self.assertEqual(self.mail, [])

    def test_no_mail_to_the_releaser_administrator_or_a_disabled_user(self):
        for owner in ("boss@example.com", "Administrator", "gone@example.com"):
            self.release(owner=owner)
        self.assertEqual(self.mail, [])

    def release_bom(self):
        self.on_bom_update(Row(doctype="PLM BOM", name="BOM-P-1-A", owner="eng@example.com",
                               state="Released", get_doc_before_save=lambda: Row(state="In Review")))

    def test_the_owner_of_a_bom_released_from_its_form_is_told(self):
        self.release_bom()
        (mail,) = self.mail
        self.assertEqual(mail["recipients"], ["eng@example.com"])
        self.assertEqual(mail["subject"], "BOM-P-1-A has been released by boss@example.com")

    def test_a_change_order_release_does_not_mail_for_each_bom(self):
        self.frappe.flags.plm_eco_release = True
        self.release_bom()
        self.assertEqual(self.mail, [])


if __name__ == "__main__":
    unittest.main()
