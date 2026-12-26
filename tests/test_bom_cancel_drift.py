# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""A BOM cancelled in ERPNext waits for a manual retry and notifies the owner."""

import datetime
import importlib
import sys
import types
import unittest
from unittest import mock

from chatnext_plm.logic import sync_queue
from tests.fake_frappe import notification_log


class TestBomCancelDrift(unittest.TestCase):
    def setUp(self):
        self.values, self.mail, self.cleared = {}, [], []
        self.linked, self.owner = "ERP-1", "engineer@example.com"
        frappe = types.ModuleType("frappe")
        frappe.flags = {}
        frappe.session = types.SimpleNamespace(user="Administrator")
        frappe._ = lambda s: s
        frappe.log_error = lambda **k: None
        frappe.clear_last_message = lambda: self.cleared.append(True)
        frappe.utils = types.ModuleType("frappe.utils")
        frappe.utils.now_datetime = datetime.datetime.now
        frappe.utils.get_url_to_form = lambda doctype, name: "https://site/%s" % name
        frappe.sendmail = lambda **k: self.mail.append(k)
        frappe.get_all = lambda *a, **k: []  # nobody is disabled
        frappe.db = types.SimpleNamespace(
            get_value=lambda doctype, name, field: self.linked if field == "erpnext_bom" else self.owner,
            set_value=lambda dt, name, values, **k: self.values.update(values))
        self.frappe = frappe
        patcher = mock.patch.dict(sys.modules, {
            "frappe": frappe, "frappe.utils": frappe.utils, **notification_log([])})
        patcher.start()
        self.addCleanup(patcher.stop)
        sys.modules.pop("chatnext_plm.integration.guards", None)
        sys.modules.pop("chatnext_plm.chatnext_plm.notifications", None)
        self.guards = importlib.import_module("chatnext_plm.integration.guards")

    def cancel(self):
        self.guards.bom_on_cancel(types.SimpleNamespace(name="ERP-1", get=lambda f: "BOM-P-A"))

    def test_not_retried_automatically_and_owner_told(self):
        self.cancel()
        now = datetime.datetime(2026, 1, 1)
        self.assertFalse(sync_queue.is_due(
            self.values["sync_status"], self.values["sync_attempts"], None, now))
        self.assertEqual(self.mail[0]["recipients"], ["engineer@example.com"])

    def test_cancelling_a_version_that_is_no_longer_used_changes_nothing(self):
        self.linked = "ERP-2"
        self.cancel()
        self.assertEqual((self.values, self.mail), ({}, []))

    def test_the_managers_are_told_when_administrator_owns_the_bom(self):
        self.owner = "Administrator"
        self.frappe.get_all = lambda doctype, **k: (
            [{"role": "PLM Manager", "parent": "m@example.com"}] if doctype == "Has Role" else ["m@example.com"]
            if k["filters"].get("enabled") == 1 else [])
        self.cancel()
        self.assertEqual([m["recipients"] for m in self.mail], [["m@example.com"]])

    def test_mail_failure_does_not_block_cancel(self):
        def broken(**kwargs):
            raise RuntimeError("no mail account")

        self.frappe.sendmail = broken
        self.cancel()
        self.assertEqual(self.values["sync_status"], "Failed")
        # The framework queues a "set up an Email Account" popup before raising.
        self.assertEqual(self.cleared, [True])


if __name__ == "__main__":
    unittest.main()
