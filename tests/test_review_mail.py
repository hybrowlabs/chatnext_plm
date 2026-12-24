# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""Submitting a part revision or BOM for review tells the people who can release it."""
import unittest

from tests.fake_frappe import FrappeTest, Row


def record(state, before=None, doctype="PLM Item Revision", name="P-1-A"):
    old = None if before is None else Row(state=before)
    return Row(doctype=doctype, name=name, state=state, get_doc_before_save=lambda: old)


class TestReviewMail(FrappeTest):
    def setUp(self):
        super().setUp()
        self.mail = []
        self.frappe.sendmail = lambda **kwargs: self.mail.append(kwargs)
        self.frappe.utils.now_datetime = lambda: None
        self.frappe.utils.get_url_to_form = lambda doctype, name: "https://site/" + name
        self.frappe.session.user = "eng@example.com"
        users = ("boss@example.com", "gone@example.com", "eng@example.com")
        self.frappe.tables = {
            "Has Role": [{"role": "PLM Manager", "parenttype": "User", "parent": u} for u in users],
            "User": [{"name": u, "enabled": int(u != "gone@example.com")} for u in users],
        }
        self.on_update = self.load("chatnext_plm.notifications").on_review_update

    def test_managers_are_told_who_submitted_what(self):
        for doctype in ("PLM Item Revision", "PLM BOM"):
            self.mail.clear()
            self.on_update(record("In Review", before="Draft", doctype=doctype))
            self.assertEqual(self.mail[0]["recipients"], ["boss@example.com"])
            self.assertIn("eng@example.com", self.mail[0]["subject"])
            self.assertIn("https://site/P-1-A", self.mail[0]["message"])
            self.assertEqual(self.mail[0]["reference_doctype"], doctype)

    def test_only_the_move_into_review_mails(self):
        self.on_update(record("In Review", before="In Review"))
        self.on_update(record("Draft", before="In Review"))
        self.on_update(record("Released", before="In Review"))
        self.assertEqual(self.mail, [])

    def test_a_site_without_mail_still_submits(self):
        def broken(**kwargs):
            raise RuntimeError("no email account")

        self.frappe.sendmail = broken
        self.frappe.clear_last_message = lambda: None
        self.frappe.log_error = lambda **kwargs: None
        self.on_update(record("In Review", before="Draft"))


if __name__ == "__main__":
    unittest.main()
