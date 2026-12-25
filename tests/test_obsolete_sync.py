# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""A blocked obsoletion stays retryable and succeeds once the blocker clears."""

import importlib
import sys
import types
import unittest
from unittest import mock


class Doc(dict):
    __getattr__ = dict.get

    def as_dict(self):
        return dict(self)

    def save(self, **kwargs):
        self["saved"] = True


class TestObsoleteSync(unittest.TestCase):
    def setUp(self):
        self.rev = Doc(name="P-A", part_number="P", state="Obsolete", erpnext_item="P")
        self.item = Doc(name="P", disabled=0)
        self.status, self.open_work_orders = {}, 0

        frappe = types.ModuleType("frappe")
        frappe.flags = {}
        frappe._ = lambda s: s
        frappe.get_all = lambda *a, **k: []
        frappe.get_doc = lambda doctype, name: self.item if doctype == "Item" else self.rev
        frappe.db = types.SimpleNamespace(
            exists=lambda *a, **k: None,
            count=lambda *a, **k: self.open_work_orders,
            sql=lambda *a, **k: [[0]],
            set_value=lambda dt, name, values, **k: self.status.update(values))
        self.frappe = frappe
        patcher = mock.patch.dict(sys.modules, {"frappe": frappe})
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in ("chatnext_plm.integration.service", "chatnext_plm.integration.guards"):
            sys.modules.pop(name, None)
        self.service = importlib.import_module("chatnext_plm.integration.service")

    def test_blocked_then_retried_through_sync_handler(self):
        self.open_work_orders = 1
        result = self.service.sync_item_revision("P-A")
        self.assertEqual(result["action"], "blocked")
        self.assertIn("open Work Order", result["errors"][0])
        self.assertEqual(self.status["sync_status"], "Failed")
        self.assertEqual(self.item["disabled"], 0)

        self.open_work_orders = 0
        self.assertEqual(self.service.sync_item_revision("P-A")["action"], "update")
        self.assertEqual(self.item["disabled"], 1)
        self.assertEqual(self.status["sync_status"], "Synced")

    def test_a_stopped_work_order_can_be_resumed_so_it_keeps_the_item_enabled(self):
        for status, disabled in (("Stopped", 0), ("Completed", 1)):
            self.frappe.db.count = lambda doctype, filters, status=status: int(status in filters["status"][1])
            self.service.sync_item_revision("P-A")
            self.assertEqual(self.item["disabled"], disabled, status)


if __name__ == "__main__":
    unittest.main()
