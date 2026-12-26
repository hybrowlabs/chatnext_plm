# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""run_one undoes a failing handler's writes but keeps the Failed status and log."""

import copy
import datetime
import importlib
import sys
import types
import unittest


class FakeDB:
    def __init__(self):
        self.data, self.marks = {"old_bom_active": 1}, {}
        self.calls = []
        self.exists = True

    def savepoint(self, name):
        self.marks[name] = copy.deepcopy(self.data)

    def rollback(self, save_point):
        self.data = copy.deepcopy(self.marks[save_point])

    def get_value(self, *args, **kwargs):
        self.calls.append("lock" if kwargs.get("for_update") else "read")
        if not self.exists:
            return None
        return types.SimpleNamespace(name="B1", sync_attempts=0) if kwargs.get("as_dict") else 0

    def commit(self):
        self.calls.append("commit")

    def set_value(self, doctype, name, values, **kwargs):
        self.data.update(values)


class TestSyncRollback(unittest.TestCase):
    def setUp(self):
        self.db = FakeDB()
        frappe = types.ModuleType("frappe")
        frappe._ = lambda s: s
        frappe.db = self.db
        frappe.whitelist = lambda *a, **k: (lambda f: f)
        frappe.get_hooks = lambda name: {"PLM BOM": ["handler"]} if name == "plm_sync_handlers" else []
        frappe.get_attr = lambda path: self.handler
        frappe.log_error = lambda **k: self.db.data.update(error_log=1)
        frappe.get_doc = lambda values: types.SimpleNamespace(
            insert=lambda **k: self.db.data.update(sync_log=values["result"]))
        utils = types.ModuleType("frappe.utils")
        utils.now_datetime = lambda: datetime.datetime(2026, 1, 1)
        stubs = {"frappe": frappe, "frappe.utils": utils}
        names = [*stubs, "chatnext_plm.sync_jobs"]
        self.saved = {name: sys.modules.get(name) for name in names}
        sys.modules.update(stubs)
        sys.modules.pop("chatnext_plm.sync_jobs", None)
        self.jobs = importlib.import_module("chatnext_plm.sync_jobs")

    def tearDown(self):
        for name, module in self.saved.items():
            sys.modules.pop(name, None)
            if module:
                sys.modules[name] = module

    def test_exception_rolls_back_handler_writes(self):
        def handler(name):
            self.db.data["old_bom_active"] = 0
            raise RuntimeError("submit failed")

        self.handler = handler
        self.assertEqual(self.jobs.run_one("PLM BOM", "B1"), "Failed")
        self.assertEqual(self.db.data["old_bom_active"], 1)
        self.assertEqual(self.db.data["sync_status"], "Failed")
        self.assertEqual(self.db.data["sync_log"], "Failed")
        self.assertEqual(self.db.data["error_log"], 1)

    def test_success_keeps_handler_writes(self):
        self.handler = lambda name: self.db.data.update(old_bom_active=0)
        self.assertEqual(self.jobs.run_one("PLM BOM", "B1"), "Synced")
        self.assertEqual(self.db.data["old_bom_active"], 0)

    def test_a_blocked_plan_is_a_failure_and_any_other_answer_a_success(self):
        for answer, status, error in (
                ({"action": "blocked", "errors": ["No unit", "No group"]}, "Failed", "No unit; No group"),
                ({"action": "blocked"}, "Failed", "Sync blocked"),
                ({"action": "create"}, "Synced", None), ({"action": "noop"}, "Synced", None)):
            self.handler = lambda name: answer
            with self.subTest(answer):
                self.assertEqual(self.jobs.run_one("PLM BOM", "B1"), status)
                self.assertEqual(self.db.data["sync_error"] or None, error)

    def test_a_record_without_a_handler_is_left_alone(self):
        self.assertIsNone(self.jobs.run_one("PLM Item Revision", "P-A"))
        self.assertEqual((self.db.calls, self.db.data), ([], {"old_bom_active": 1}))

    def test_the_record_is_locked_in_a_new_transaction_before_anything_is_read(self):
        # A second job for the same record must wait, then see what the first one committed.
        self.handler = lambda name: self.db.calls.append("handler")
        self.jobs.run_one("PLM BOM", "B1")
        self.assertEqual(self.db.calls[:3], ["commit", "lock", "handler"])  # later reads follow

    def test_a_record_deleted_while_it_waited_is_skipped(self):
        self.db.exists = False
        self.handler = lambda name: self.db.calls.append("handler")
        self.assertIsNone(self.jobs.run_one("PLM BOM", "B1"))
        self.assertEqual(self.db.calls, ["commit", "lock"])
        self.assertNotIn("sync_log", self.db.data)

    def test_a_log_row_does_not_stop_anyone_deleting_the_erpnext_record_it_names(self):
        from chatnext_plm import hooks

        self.assertIn("PLM Sync Log", hooks.ignore_links_on_delete)


if __name__ == "__main__":
    unittest.main()
