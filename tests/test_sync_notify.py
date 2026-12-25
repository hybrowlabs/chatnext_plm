# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""The owner is told once, when the automatic sync retries are used up."""

from tests.fake_frappe import FrappeTest, Row

BOM = "PLM BOM"


class TestSyncGiveUpMail(FrappeTest):
    def setUp(self):
        super().setUp()
        self.mails = []
        self.frappe.tables[BOM] = [{"name": "B1", "owner": "eng@example.com", "sync_attempts": 0}]
        self.frappe.get_hooks = lambda name: {BOM: ["handler"]} if name == "plm_sync_handlers" else []
        self.frappe.get_attr = lambda path: self.fail_sync
        self.frappe.db.savepoint = lambda name: None
        self.frappe.db.rollback = lambda save_point: None
        self.frappe.log_error = lambda **kw: None
        self.frappe.clear_last_message = lambda: None
        self.frappe.get_doc = lambda values: Row(insert=lambda **kw: None)
        self.frappe.sendmail = lambda **message: self.mails.append(message)
        self.jobs = self.load("sync_jobs")

    def fail_sync(self, name):
        raise RuntimeError("Item Group <b> missing")

    def test_one_mail_when_the_last_retry_fails(self):
        for _attempt in range(4):
            self.jobs.run_one(BOM, "B1")
        self.assertEqual(self.mails, [])
        self.jobs.run_one(BOM, "B1")
        self.assertEqual([m["recipients"] for m in self.mails], [["eng@example.com"]])
        self.assertIn("B1", self.mails[0]["subject"])
        self.assertIn("Item Group &lt;b&gt; missing", self.mails[0]["message"])

    def test_a_mail_failure_does_not_break_the_job(self):
        def refuse(**message):
            raise RuntimeError("no Email Account")

        self.frappe.sendmail = refuse
        self.frappe.tables[BOM][0]["sync_attempts"] = 4
        self.assertEqual(self.jobs.run_one(BOM, "B1"), "Failed")

    def test_managers_are_told_when_the_owner_has_left_or_is_no_person(self):
        self.frappe.tables["User"] = [{"name": "eng@example.com", "enabled": 0},
                                      {"name": "m@example.com", "enabled": 1}]
        self.frappe.tables["Has Role"] = [
            {"role": "PLM Manager", "parenttype": "User", "parent": "m@example.com"}]
        for owner in ("eng@example.com", "Administrator", "Guest", None):
            self.mails.clear()
            self.frappe.tables[BOM][0].update(owner=owner, sync_attempts=4)
            self.jobs.run_one(BOM, "B1")
            self.assertEqual([m["recipients"] for m in self.mails], [["m@example.com"]], owner)

    def test_a_failure_without_a_text_still_gives_a_reason(self):
        self.frappe.get_attr = lambda path: self.fail_without_text
        self.jobs.run_one(BOM, "B1")
        self.assertEqual(self.frappe.tables[BOM][0]["sync_error"], "Sync failed")

    def fail_without_text(self, name):
        raise RuntimeError
