# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""An auto-release ECO that waited for its effective date is released when it arrives."""
import types

from tests.test_eco_release_controller import ECOControllerCase

TODAY = "2026-01-20"  # fake_frappe.NOW


class TestDueRelease(ECOControllerCase):
    def setUp(self):
        super().setUp()
        self.frappe.tables["PLM ECO Type"] = [
            {"name": "Change", "auto_release": 1}, {"name": "Manual", "auto_release": 0}]
        self.frappe.tables["Comment"] = []

    def queued(self, **eco):
        row = dict({"name": "ECO-1", "eco_type": "Change", "state": "Approved",
                    "effective_date": TODAY}, **eco)
        self.frappe.tables["PLM ECO"] = [row]
        self.frappe.enqueued = []
        self.reminded = []
        self.controller.notifications = types.SimpleNamespace(
            remind_due_releases=lambda ecos: self.reminded.append([e.name for e in ecos]))
        self.controller.release_due_ecos()
        return [job["name"] for job in self.frappe.enqueued]

    def test_queues_on_the_effective_date_and_after(self):
        self.assertEqual(self.queued(), ["ECO-1"])
        self.assertEqual(self.queued(effective_date="2026-01-01"), ["ECO-1"])

    def test_leaves_the_rest_alone(self):
        self.assertEqual(self.queued(effective_date="2026-01-21"), [])
        self.assertEqual(self.queued(effective_date=None), [])
        self.assertEqual(self.queued(eco_type="Manual"), [])
        self.assertEqual(self.queued(state="In Approval"), [])

    def test_does_not_retry_a_release_that_failed(self):
        self.frappe.tables["Comment"] = [{
            "reference_doctype": "PLM ECO", "reference_name": "ECO-1",
            "content": "Automatic release failed: P-B is Cancelled"}]
        self.assertEqual(self.queued(), [])
        self.assertEqual(self.reminded, [["ECO-1"]])

    def test_managers_are_reminded_of_what_they_release_by_hand(self):
        self.queued(eco_type="Manual")
        self.assertEqual(self.reminded, [["ECO-1"]])
        for eco in ({}, {"eco_type": "Manual", "effective_date": "2026-01-21"},
                    {"eco_type": "Manual", "effective_date": None}, {"eco_type": "Manual", "state": "Released"}):
            self.queued(**eco)
            self.assertEqual(self.reminded, [[]], eco)

    def test_runs_daily(self):
        import ast
        import pathlib

        hooks = pathlib.Path(__file__).resolve().parents[1] / "chatnext_plm/hooks.py"
        events = next(ast.literal_eval(n.value) for n in ast.parse(hooks.read_text()).body
                      if isinstance(n, ast.Assign) and n.targets[0].id == "scheduler_events")
        self.assertIn("chatnext_plm.chatnext_plm.doctype.plm_eco.plm_eco.release_due_ecos",
                      events["daily"])
