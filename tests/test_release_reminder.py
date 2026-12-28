# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""Document controllers hear once a day which drafts wait for release."""
import datetime
import unittest

from tests.fake_frappe import FrappeTest

NOW = datetime.datetime(2026, 3, 10, 6, 0)
YESTERDAY = datetime.datetime(2026, 3, 9, 17, 0)


def document(name, **values):
    return dict({"name": name, "title": "Plate " + name, "state": "Draft", "version": 2,
                 "checked_out_by": None}, **values)


def version(parent, checked_in_on, number=2):
    return {"parent": parent, "parenttype": "PLM Document", "version": number,
            "checked_in_on": checked_in_on}


class TestReleaseReminder(FrappeTest):
    def setUp(self):
        super().setUp()
        self.mail = []
        self.frappe.sendmail = lambda **kwargs: self.mail.append(kwargs)
        self.frappe.utils.now_datetime = lambda: NOW
        self.frappe.utils.get_url_to_form = lambda doctype, name: "https://site/" + name
        self.frappe.tables = {
            "PLM Document": [document("D1")],
            "PLM Document Version": [version("D1", YESTERDAY)],
            "Has Role": [
                {"role": "PLM Document Controller", "parenttype": "User", "parent": "dc@example.com"},
                {"role": "PLM Manager", "parenttype": "User", "parent": "mgr@example.com"}],
            "User": [{"name": "dc@example.com", "enabled": 1},
                     {"name": "mgr@example.com", "enabled": 1}]}
        self.remind = self.load("chatnext_plm.notifications").remind_documents_to_release

    def test_controllers_get_one_mail_with_links(self):
        self.frappe.tables["PLM Document"].append(document("D2", title="<b>x</b>"))
        self.frappe.tables["PLM Document Version"].append(version("D2", YESTERDAY))
        self.remind()
        (mail,) = self.mail
        self.assertEqual(mail["recipients"], ["dc@example.com"])
        self.assertEqual(mail["subject"], "Waiting for release: 2 documents checked in yesterday")
        self.assertIn('href="https://site/D1"', mail["message"])
        self.assertIn("&lt;b&gt;x&lt;/b&gt;", mail["message"])

    def test_only_the_current_version_checked_in_yesterday_counts(self):
        for checked_in_on in (NOW, YESTERDAY - datetime.timedelta(days=1)):
            self.frappe.tables["PLM Document Version"] = [
                version("D1", checked_in_on), version("D1", YESTERDAY, number=1)]
            self.remind()
        self.assertEqual(self.mail, [])

    def test_held_and_released_documents_do_not_wait(self):
        for values in ({"checked_out_by": "a@example.com"}, {"state": "Released"}):
            self.frappe.tables["PLM Document"] = [document("D1", **values)]
            self.remind()
        self.assertEqual(self.mail, [])

    def test_managers_are_told_when_there_is_no_controller(self):
        self.frappe.tables["Has Role"] = self.frappe.tables["Has Role"][1:]
        self.remind()
        self.assertEqual(self.mail[0]["recipients"], ["mgr@example.com"])

    def test_it_runs_daily(self):
        from chatnext_plm import hooks

        self.assertIn("chatnext_plm.chatnext_plm.notifications.remind_documents_to_release",
                      hooks.scheduler_events["daily"])

    def test_managers_get_one_mail_about_approved_changes_that_are_due(self):
        self.frappe.utils.formatdate = lambda date: "9 March"
        remind = self.load("chatnext_plm.notifications").remind_due_releases
        remind([])
        self.assertEqual(self.mail, [])
        remind([{"name": "ECO-1", "title": "<b>x</b>", "effective_date": "2026-03-09"},
                {"name": "ECO-2", "title": "y", "effective_date": "2026-03-09"}])
        (mail,) = self.mail
        self.assertEqual(mail["recipients"], ["mgr@example.com"])
        self.assertEqual(mail["subject"], "Waiting for release: 2 approved changes reached their effective date")
        self.assertIn("&lt;b&gt;x&lt;/b&gt;, effective 9 March", mail["message"])
        self.assertIn('href="https://site/ECO-2"', mail["message"])


if __name__ == "__main__":
    unittest.main()
