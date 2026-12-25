# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
import datetime
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from chatnext_plm.logic import impact, notify  # noqa: E402


class TestImpact(unittest.TestCase):
    def test_codes(self):
        rows = [{"item_revision_from": "P1-A", "item_revision_to": "P1-B"}, {"item_revision_from": "P1-B"}, {}]
        self.assertEqual(impact.affected_item_codes(rows, lambda r: r.split("-")[0]), ["P1"])
        self.assertEqual(impact.affected_item_codes(rows), ["P1-A", "P1-B"])

    def test_build(self):
        wos = [
            {"name": "WO1", "production_item": "X", "status": "In Process", "qty": 10, "produced_qty": 4, "bom_no": "B1"},
            {"name": "WO2", "production_item": "X", "status": "Completed"},
            {"name": "WO3", "production_item": "Y", "status": "Not Started", "bom_no": "B9"},
            {"name": "WO4", "production_item": "Z", "status": "Not Started", "bom_no": "B1"},
        ]
        bins = [{"item_code": "X", "actual_qty": 3}, {"item_code": "X", "actual_qty": 2}, {"item_code": "C", "actual_qty": 7}, {"item_code": "Q", "actual_qty": 1}]
        imp = impact.build_impact(["X"], wos, bins, {"X": ["C"]}, affected_boms=["B1"])
        self.assertEqual([w["name"] for w in imp["open_work_orders"]], ["WO1", "WO4"])
        self.assertEqual(imp["stock"], {"X": 5.0, "C": 7.0})
        self.assertTrue(imp["has_blockers"])
        text = impact.format_summary(imp)
        self.assertIn("WO1", text)
        self.assertIn("6 remaining", text)

    def test_no_impact(self):
        imp = impact.build_impact(["X"], [], [])
        self.assertFalse(imp["has_blockers"])
        self.assertEqual(imp["stock"], {"X": 0.0})

    def test_a_change_without_parts_says_there_is_no_stock(self):
        lines = impact.format_summary(impact.build_impact([], [], [])).split("\n")
        self.assertIn("On-hand stock: none", lines)

    def test_the_stock_heading_stands_alone_above_its_parts(self):
        lines = impact.format_summary(impact.build_impact(["X"], [], [])).split("\n")
        self.assertEqual(lines[lines.index("On-hand stock:") + 1], "  - X: 0")


class TestNotify(unittest.TestCase):
    def test_pending(self):
        approvals = [
            {"approver_role": "PLM Approver", "decision": "Pending"},
            {"approver_role": "Quality", "user": "q@example.com", "decision": "Pending"},
            {"approver_role": "PLM Manager", "decision": "Approved"},
            {"approver_role": "PLM Approver"},
        ]
        roles = {"PLM Approver": ["a@example.com", "q@example.com"], "PLM Manager": ["m@example.com"]}
        self.assertEqual(notify.pending_approvers(approvals, roles), ["a@example.com", "q@example.com"])

    def test_aging(self):
        now = datetime.datetime(2026, 1, 10)
        rows = [{"name": "E1", "state": "In Approval", "modified": datetime.datetime(2026, 1, 1)},
                {"name": "E2", "state": "In Approval", "modified": datetime.datetime(2026, 1, 9)},
                {"name": "E3", "state": "Draft", "modified": datetime.datetime(2025, 1, 1)}]
        self.assertEqual([r["name"] for r in notify.aging_approvals(rows, now)], ["E1"])

    def test_subjects(self):
        self.assertIn("ECO-1", notify.approval_subject("ECO-1", "T"))
        self.assertEqual(notify.decision_subject("ECO-1", "Approved"), "ECO-1 is now Approved")

    def test_stale_checkouts(self):
        now = datetime.datetime(2026, 1, 20)
        rows = [
            {"name": "D1", "checked_out_by": "a@x.com", "checked_out_on": datetime.datetime(2026, 1, 1)},
            {"name": "D2", "checked_out_by": "b@x.com", "checked_out_on": datetime.datetime(2026, 1, 19)},
            {"name": "D0", "checked_out_by": "c@x.com", "checked_out_on": datetime.datetime(2025, 12, 1)},
            {"name": "D3", "checked_out_by": None, "checked_out_on": None},
        ]
        self.assertEqual([r["name"] for r in notify.stale_checkouts(rows, now, 7)], ["D0", "D1"])
        self.assertEqual(notify.stale_checkouts(rows, now, 0), [])
        self.assertIn("D1", notify.stale_checkout_subject("D1", "T", "a@x.com", 19))


class TestSettingsDoctype(unittest.TestCase):
    def test_settings_shape(self):
        import json
        path = os.path.join(os.path.dirname(__file__), "..", "chatnext_plm", "chatnext_plm", "doctype",
                            "plm_settings", "plm_settings.json")
        d = json.load(open(path))
        self.assertEqual(d["issingle"], 1)
        names = {f["fieldname"] for f in d["fields"]}
        for n in ("stale_checkout_days", "approval_reminder_days", "enable_release_sync"):
            self.assertIn(n, names)


if __name__ == "__main__":
    unittest.main()
