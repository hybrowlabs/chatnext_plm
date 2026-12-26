# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""The hourly retry: spent records must not fill its bounded page, and it pauses while the sync is off."""

import unittest

from tests.fake_frappe import FrappeTest, Row


class TestRetryWindow(FrappeTest):
    def test_records_without_retries_left_do_not_hide_a_due_one(self):
        jobs = self.load("sync_jobs")
        spent = [{"name": "old-%d" % i, "sync_status": "Failed", "sync_attempts": 5}
                 for i in range(500)]
        self.frappe.tables["PLM BOM"] = spent + [
            {"name": "due", "sync_status": "Queued", "sync_attempts": 0}]
        # The fake ignores limits; the database applies them after the filters.
        everything = self.frappe.get_all
        self.frappe.get_all = lambda *a, limit=None, **k: [Row(r) for r in everything(*a, **k)[:limit]]
        ran = []
        jobs.run_one = lambda doctype, name, spent: ran.append(name)
        jobs.retry_due_syncs()
        self.assertEqual(ran, ["due"])

    def test_nothing_is_sent_while_the_sync_is_off(self):
        jobs = self.load("sync_jobs")
        self.frappe.tables["PLM BOM"] = [{"name": "due", "sync_status": "Failed", "sync_attempts": 1}]
        ran = []
        jobs.run_one = lambda doctype, name, spent: ran.append(name)
        self.frappe.singles["PLM Settings", "enable_release_sync"] = 0
        jobs.retry_due_syncs()
        self.assertEqual(ran, [])
        self.frappe.singles["PLM Settings", "enable_release_sync"] = 1
        jobs.retry_due_syncs()
        self.assertEqual(ran, ["due"])


if __name__ == "__main__":
    unittest.main()
