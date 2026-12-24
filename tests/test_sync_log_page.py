# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""The administrator reads the ERPNext sync history inside the app (#463)."""
import json
import unittest

from tests.fake_frappe import FrappeTest
from tests.test_studio_app import pages


class TestSyncLogPage(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.tables["PLM Sync Log"] = [
            {"name": "L1", "object_type": "Item", "source_doctype": "PLM Item Revision",
             "source": "P-1-A", "result": "Success", "message": None,
             "timestamp": "2026-03-01 10:00:00.123456"}]
        self.frappe.utils.nowdate = lambda: "2026-03-02"
        self.api = self.load("api.admin")

    def test_the_administrator_reads_the_history(self):
        self.frappe.roles = ["PLM Administrator"]
        (row,) = self.api.get_sync_log()
        self.assertEqual((row["result"], row["when"]), ("Success", "1 Mar, 10:00"))

    def test_an_engineer_does_not(self):
        self.frappe.roles = ["PLM Engineer"]
        with self.assertRaises(self.frappe.PermissionError):
            self.api.get_sync_log()

    def test_the_administrator_is_not_sent_to_the_desk(self):
        built = {p["route"]: json.dumps(p) for p in pages().values()}
        self.assertIn("/plm/sync-log", built["/admin"])
        for route in ("/admin", "/sync-log"):
            self.assertNotIn("/desk/plm-sync-log", built[route], route)


if __name__ == "__main__":
    unittest.main()
