# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""A later-stage approver has waited since they were asked, not since submission."""
import unittest
from datetime import datetime, timedelta

from chatnext_plm.logic import eco_logic, notify, open_work

NOW = datetime(2026, 1, 20, 12)


def ago(days):
    return NOW - timedelta(days=days)


ECO = {"name": "E", "state": "In Approval", "submitted_on": ago(10), "modified": ago(1)}
ASKED_YESTERDAY = [
    {"parent": "E", "approver_role": "PLM Approver", "stage": 1, "decision": "Approved",
     "decided_on": ago(1)},
    {"parent": "E", "approver_role": "PLM Quality Manager", "stage": 2, "decision": "Pending"},
]


class TestStageAgeing(unittest.TestCase):
    def test_the_first_stage_waits_since_submission(self):
        rows = [dict(r, decision="Pending", decided_on=None) for r in ASKED_YESTERDAY]
        self.assertEqual(eco_logic.asked_on(ECO, rows), ago(10))

    def test_a_later_stage_waits_since_the_earlier_ones_approved(self):
        self.assertEqual(eco_logic.asked_on(ECO, ASKED_YESTERDAY), ago(1))

    def test_a_decision_from_before_resubmission_does_not_count(self):
        rows = [dict(ASKED_YESTERDAY[0], decided_on=ago(30)), ASKED_YESTERDAY[1]]
        self.assertEqual(eco_logic.asked_on(ECO, rows), ago(10))

    def test_the_report_counts_days_since_asked(self):
        rows = open_work.aging_approval_rows([ECO], ASKED_YESTERDAY, NOW)
        self.assertEqual([r["days_waiting"] for r in rows], [1])
        self.assertEqual(open_work.aging_approval_rows([ECO], ASKED_YESTERDAY, NOW, min_days=5), [])

    def test_no_reminder_until_the_current_stage_has_waited(self):
        eco = dict(ECO, asked_on=ago(1))
        self.assertEqual(notify.aging_approvals([eco], NOW, 3), [])
        self.assertEqual(notify.aging_approvals([eco], NOW + timedelta(days=3), 3), [eco])


if __name__ == "__main__":
    unittest.main()
