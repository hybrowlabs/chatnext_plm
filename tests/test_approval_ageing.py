# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""How long a change order has waited for approval."""

import datetime
import unittest

from chatnext_plm.logic import notify, persona
from tests import test_eco_release_controller as release
from tests.fake_frappe import NOW, FrappeTest

LONG_AGO = NOW - datetime.timedelta(days=9)


def record(state, submitted_on=LONG_AGO, modified=NOW):
    return {"name": "ECO-1", "state": state, "submitted_on": submitted_on, "modified": modified}


class TestAgeingRule(unittest.TestCase):
    def test_a_later_save_does_not_restart_the_wait(self):
        rows = persona.aging([record("In Approval")], NOW, 5)
        self.assertEqual([r["days_waiting"] for r in rows], [9])
        self.assertEqual(len(notify.aging_approvals([record("In Approval")], NOW, 3)), 1)

    def test_other_states_and_older_records_use_the_last_change(self):
        self.assertEqual(persona.aging([record("Rejected")], NOW, 1), [])
        old = record("In Approval", submitted_on=None, modified=LONG_AGO)
        self.assertEqual(persona.aging([old], NOW, 1)[0]["days_waiting"], 9)
        self.assertEqual(len(notify.aging_approvals([old], NOW, 3)), 1)


class TestSubmittedOn(release.ECOControllerCase):
    def test_submitting_stamps_the_time(self):
        self.frappe.tables["PLM ECO Type Role"] = [
            {"parent": "Change", "parenttype": "PLM ECO Type", "role": "PLM Approver"}]
        self.revisions(("P-A", "Released"), ("P-B", "Draft"))
        doc = self.eco(state="Draft", decision="Pending")
        doc.submitted_on = None
        doc.state = "In Approval"
        doc.save()
        self.assertEqual(doc.submitted_on, NOW)

    def test_a_save_payload_cannot_move_it(self):
        self.revisions(("P-A", "Released"), ("P-B", "Draft"))
        doc = self.eco(state="In Approval", decision="Pending")
        doc._before.submitted_on = LONG_AGO
        doc.submitted_on = NOW
        doc.save()
        self.assertEqual(doc.submitted_on, LONG_AGO)


class TestAgingApprovalsReport(FrappeTest):
    def run_report(self, filters=None):
        module = self.load("chatnext_plm.report.plm_aging_approvals.plm_aging_approvals")
        return module.execute(filters)[1]

    def setUp(self):
        super().setUp()
        eco = {"title": "t", "eco_type": "Change", "priority": "High"}
        self.frappe.tables.update({
            "PLM ECO": [dict(record("In Approval"), **eco),
                        dict(record("In Approval", submitted_on=NOW), name="ECO-2", **eco),
                        dict(record("Draft"), name="ECO-3", **eco)],
            "PLM ECO Approval": [
                {"parent": name, "parenttype": "PLM ECO", "approver_role": role,
                 "user": None, "decision": decision}
                for name, role, decision in (
                    ("ECO-1", "PLM Approver", "Approved"),
                    ("ECO-1", "PLM Quality Manager", "Pending"),
                    ("ECO-2", "PLM Approver", "Pending"),
                    ("ECO-3", "PLM Approver", "Pending"))]})

    def test_one_line_per_pending_approval_oldest_first(self):
        self.assertEqual(
            [(r["eco"], r["approver_role"], r["days_waiting"]) for r in self.run_report()],
            [("ECO-1", "PLM Quality Manager", 9), ("ECO-2", "PLM Approver", 0)])

    def test_minimum_days_filter(self):
        self.assertEqual([r["eco"] for r in self.run_report({"min_days": 5})], ["ECO-1"])


if __name__ == "__main__":
    unittest.main()
