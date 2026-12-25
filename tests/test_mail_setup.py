# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""A site that cannot send mail must still let change orders move."""
import sys
import types
import unittest

from tests.fake_frappe import NOW, FrappeTest


class TestMailFailure(FrappeTest):
    def setUp(self):
        super().setUp()
        self.logged, self.tried = [], []

        def sendmail(**kwargs):
            self.tried.append(kwargs["recipients"])
            raise RuntimeError("Please setup default outgoing Email Account")

        self.frappe.sendmail = sendmail
        self.frappe.log_error = lambda title=None, **kwargs: self.logged.append(title)
        self.frappe.clear_last_message = lambda: None
        self.frappe.utils.now_datetime = lambda: NOW
        self.frappe.utils.get_url_to_form = lambda doctype, name: "https://site/eco/" + name
        self.module = self.load("chatnext_plm.notifications")

    def test_a_decision_is_not_blocked(self):
        self.approve()
        self.assertEqual(self.tried, [["eng@example.com"]])
        self.assertEqual(len(self.logged), 1)

    def approve(self):
        eco = types.SimpleNamespace(
            name="ECO-1", doctype="PLM ECO", title="Widget", state="Approved", approvals=[], eco_type="Change",
            requested_by="eng@example.com", get_doc_before_save=lambda: None)
        self.module.on_eco_update(eco)

    def test_a_message_that_cannot_be_listed_is_still_mailed(self):
        def full(users, message):
            raise RuntimeError("Queue is down")

        sys.modules["frappe.desk.doctype.notification_log.notification_log"].enqueue_create_notification = full
        self.approve()
        self.assertEqual(self.tried, [["eng@example.com"]])
        self.assertEqual(self.logged, ["PLM notification failed: ECO-1"] * 2)

    def test_one_failed_reminder_does_not_stop_the_others(self):
        self.frappe.db.get_single_value = lambda doctype, field: None
        long_ago = NOW.replace(year=NOW.year - 1)
        self.frappe.tables["PLM Document"] = [
            {"name": name, "title": name, "checked_out_by": user, "checked_out_on": long_ago}
            for name, user in (("D1", "a@example.com"), ("D2", "b@example.com"))]
        self.module.remind_stale_checkouts()
        self.assertEqual(self.tried, [["a@example.com"], ["b@example.com"]])


if __name__ == "__main__":
    unittest.main()
