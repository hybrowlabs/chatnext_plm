# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

import unittest
from datetime import datetime, timedelta

from chatnext_plm.logic import drift, sync_queue as q

NOW = datetime(2026, 1, 1, 12, 0)


class TestSyncQueue(unittest.TestCase):
	def test_backoff_grows_and_caps(self):
		self.assertEqual(q.backoff_delay(0), timedelta(0))
		self.assertEqual(q.backoff_delay(1), timedelta(minutes=5))
		self.assertEqual(q.backoff_delay(3), timedelta(minutes=20))
		self.assertEqual(q.backoff_delay(20), timedelta(minutes=q.MAX_DELAY_MINUTES))

	def test_is_due(self):
		self.assertTrue(q.is_due(q.QUEUED, 0, None, NOW))
		self.assertFalse(q.is_due(q.SYNCED, 0, None, NOW))
		self.assertFalse(q.is_due(q.NOT_SYNCED, 0, None, NOW))
		self.assertFalse(q.is_due(q.FAILED, 1, NOW - timedelta(minutes=4), NOW))
		self.assertTrue(q.is_due(q.FAILED, 1, NOW - timedelta(minutes=5), NOW))
		self.assertFalse(q.is_due(q.FAILED, q.MAX_ATTEMPTS, NOW - timedelta(days=9), NOW))

	def test_select_due_orders_and_limits(self):
		recs = [
			{"name": "a", "sync_status": q.FAILED, "sync_attempts": 1, "last_sync_attempt": NOW - timedelta(hours=1)},
			{"name": "b", "sync_status": q.FAILED, "sync_attempts": 1, "last_sync_attempt": NOW - timedelta(hours=2)},
			{"name": "c", "sync_status": q.SYNCED},
		]
		self.assertEqual([r["name"] for r in q.select_due(recs, NOW)], ["b", "a"])
		self.assertEqual(len(q.select_due(recs, NOW, limit=1)), 1)

	def test_outcome_failure_and_success(self):
		f = q.outcome(2, error="boom", now=NOW)
		self.assertEqual((f["sync_status"], f["sync_attempts"]), (q.FAILED, 3))
		self.assertEqual(f["log"]["result"], "Failed")
		s = q.outcome(3, now=NOW)
		self.assertEqual((s["sync_status"], s["sync_attempts"], s["sync_error"]), (q.SYNCED, 0, ""))
		self.assertEqual(s["log"]["attempt"], 4)

	def test_exhausted_and_manual_retry(self):
		self.assertTrue(q.exhausted(q.FAILED, q.MAX_ATTEMPTS))
		self.assertEqual(q.manual_retry(q.FAILED, ["PLM Manager"])["sync_status"], q.QUEUED)
		with self.assertRaises(PermissionError):
			q.manual_retry(q.FAILED, ["PLM Engineer"])
		with self.assertRaises(ValueError):
			q.manual_retry(q.SYNCED, ["PLM Manager"])

	def test_released_record_never_synced_can_be_synced_by_hand(self):
		# Released while PLM Settings had release sync off: nothing else picks it up.
		values = q.manual_retry(q.NOT_SYNCED, ["PLM Manager"], "Released")
		self.assertEqual(values["sync_status"], q.QUEUED)
		for state in (None, "Draft", "Obsolete"):
			with self.assertRaises(ValueError):
				q.manual_retry(q.NOT_SYNCED, ["PLM Manager"], state)


class TestDrift(unittest.TestCase):
	def test_item_diff(self):
		d = drift.diff_fields(
			{"description": "x ", "stock_uom": "Nos"},
			{"description": "x", "stock_uom": "Kg"},
			{"description": "description", "stock_uom": "stock_uom"},
		)
		self.assertEqual([x["field"] for x in d], ["stock_uom"])
		self.assertIn("stock_uom", drift.summarize(d))

	def test_none_equals_empty(self):
		self.assertEqual(drift.diff_fields({"a": None}, {"a": ""}, {"a": "a"}), [])
		self.assertEqual(drift.diff_fields({"a": 2.0}, {"a": 2}, {"a": "a"}), [])

	def test_bom_diff(self):
		wanted = {"quantity": 1, "items": [{"item_code": "A", "qty": 1}, {"item_code": "A", "qty": 2}]}
		found = {"quantity": 1.0, "items": [{"item_code": "A", "qty": 2.0, "uom": "Nos"}, {"item_code": "A", "qty": 1}]}
		self.assertEqual(drift.diff_bom(wanted, found, ("quantity",), 1e-9), [])
		found["items"].pop()
		self.assertEqual(drift.summarize(drift.diff_bom(wanted, found, ("quantity",), 1e-9)), "missing A")


class TestSyncWiring(unittest.TestCase):
	def test_scheduler_targets_exist(self):
		import ast
		import os

		root = os.path.join(os.path.dirname(__file__), "..", "chatnext_plm")
		with open(os.path.join(root, "hooks.py")) as fh:
			tree = ast.parse(fh.read())
		sched = next(
			ast.literal_eval(n.value)
			for n in tree.body
			if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "scheduler_events"
		)
		with open(os.path.join(root, "sync_jobs.py")) as fh:
			funcs = {n.name for n in ast.parse(fh.read()).body if isinstance(n, ast.FunctionDef)}
		for paths in sched.values():
			for path in paths:
				mod, func = path.rsplit(".", 1)
				if mod == "chatnext_plm.sync_jobs":
					self.assertIn(func, funcs)

	def test_sync_log_doctype(self):
		import json
		import os

		p = os.path.join(os.path.dirname(__file__), "..", "chatnext_plm", "chatnext_plm", "doctype", "plm_sync_log", "plm_sync_log.json")
		with open(p) as fh:
			dt = json.load(fh)
		names = [f["fieldname"] for f in dt["fields"]]
		self.assertEqual(names, dt["field_order"])
		result = next(f for f in dt["fields"] if f["fieldname"] == "result")
		self.assertEqual(result["options"], "Success\nFailed")


class TestSyncFields(unittest.TestCase):
	def test_synced_doctypes_have_tracking_fields(self):
		import json
		import os

		base = os.path.join(os.path.dirname(__file__), "..", "chatnext_plm", "chatnext_plm", "doctype")
		for d in ("plm_item_revision", "plm_bom"):
			with open(os.path.join(base, d, d + ".json")) as fh:
				names = {f["fieldname"] for f in json.load(fh)["fields"]}
			self.assertLessEqual({"sync_status", "sync_error", "sync_attempts", "last_sync_attempt"}, names, d)
