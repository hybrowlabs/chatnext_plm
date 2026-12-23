# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
import json
import os
import sys
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)

from chatnext_plm.logic import eco_history  # noqa: E402

MOD = os.path.join(ROOT, "chatnext_plm", "chatnext_plm")


def load(*p):
    with open(os.path.join(MOD, *p)) as f:
        return json.load(f)


class TestEcoHistory(unittest.TestCase):
    ecos = [
        {"name": "E1", "title": "t1", "eco_type": "A", "state": "Released", "requested_by": "u",
         "creation": "2026-01-01 10:00:00", "released_on": "2026-01-11 09:00:00"},
        {"name": "E2", "title": "t2", "eco_type": "A", "state": "Draft", "requested_by": "u",
         "creation": "2026-02-01 10:00:00", "released_on": None},
    ]
    approvals = [
        {"parent": "E1", "approver_role": "PLM Approver", "user": "a", "decision": "Approved",
         "comment": "ok", "decided_on": "2026-01-05 00:00:00"},
        {"parent": "E1", "approver_role": "PLM Quality Manager", "user": "q", "decision": "Rejected",
         "comment": "no", "decided_on": "2026-01-06 00:00:00"},
    ]

    def test_rows(self):
        rows = eco_history.build_rows(self.ecos, self.approvals)
        self.assertEqual([r["eco"] for r in rows], ["E2", "E1", "E1"])
        self.assertIsNone(rows[0]["decision"])
        self.assertEqual(rows[1]["days_to_release"], 10)
        self.assertIsNone(rows[0]["days_to_release"])

    def test_decision_filter(self):
        rows = eco_history.build_rows(self.ecos, self.approvals, "Rejected")
        self.assertEqual([(r["eco"], r["user"]) for r in rows], [("E1", "q")])

    def test_columns_match_rows(self):
        keys = {c["fieldname"] for c in eco_history.columns()}
        row = eco_history.build_rows(self.ecos, self.approvals)[0]
        self.assertEqual(keys, set(row))

    def test_report_json(self):
        r = load("report", "plm_eco_history", "plm_eco_history.json")
        self.assertEqual(r["report_type"], "Script Report")
        self.assertEqual(r["ref_doctype"], "PLM ECO")
        self.assertTrue(os.path.exists(os.path.join(MOD, "report", "plm_eco_history", "plm_eco_history.py")))


class TestDashboard(unittest.TestCase):
    def test_links_resolve(self):
        d = load("chatnext_plm_dashboard", "plm_overview", "plm_overview.json")
        cards = {json.load(open(os.path.join(MOD, "number_card", x, x + ".json")))["name"]
                 for x in os.listdir(os.path.join(MOD, "number_card"))}
        charts = {json.load(open(os.path.join(MOD, "dashboard_chart", x, x + ".json")))["name"]
                  for x in os.listdir(os.path.join(MOD, "dashboard_chart"))}
        for c in d["cards"]:
            self.assertIn(c["card"], cards)
        for c in d["charts"]:
            self.assertIn(c["chart"], charts)


if __name__ == "__main__":
    unittest.main()
