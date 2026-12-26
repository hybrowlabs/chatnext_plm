# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The daily job that deactivates replaced ERPNext BOMs once their orders are finished."""

import sys

from chatnext_plm import hooks
from chatnext_plm.logic.open_work import OPEN_SUBCONTRACTING_STATUSES
from tests.fake_frappe import FrappeTest

REVISION, BOM = "PLM Item Revision", "PLM BOM"
JOB = "chatnext_plm.sync_jobs.retire_idle_boms"


class TestRetireIdleBoms(FrappeTest):
    def setUp(self):
        super().setUp()
        self.old = {"name": "ERP-1", "item": "P", "docstatus": 1, "is_active": 1, "is_default": 0,
                    "plm_bom": "B-A"}
        self.new = dict(self.old, name="ERP-2", is_default=1, plm_bom="B-B")
        self.old_plm = {"name": "B-A", "item_revision": "P-A", "state": "Obsolete",
                        "erpnext_bom": "ERP-1", "sync_status": "Synced"}
        self.new_plm = {"name": "B-B", "item_revision": "P-B", "state": "Released",
                        "erpnext_bom": "ERP-2", "sync_status": "Synced"}
        self.order = {"name": "WO-1", "docstatus": 1, "bom_no": "ERP-1", "status": "In Process"}
        self.subcontract = {"name": "SC-1", "docstatus": 1, "status": "Completed"}
        self.frappe.tables = {
            REVISION: [{"name": "P-A", "part_number": "P", "state": "Obsolete"},
                       {"name": "P-B", "part_number": "P", "state": "Released"}],
            BOM: [self.old_plm, self.new_plm],
            "BOM": [self.old, self.new],
            "Work Order": [self.order],
            "Subcontracting Order": [self.subcontract],
            "Subcontracting Order Item": [{"parent": "SC-1", "bom": "ERP-1", "docstatus": 1}],
        }
        for name in ("chatnext_plm.sync_jobs", "chatnext_plm.integration.service"):
            sys.modules.pop(name, None)
        self.jobs = self.load("sync_jobs")
        self.ran = []
        self.jobs.run_one = lambda doctype, name: self.ran.append((doctype, name))

    def run_job(self):
        self.ran.clear()
        self.jobs.retire_idle_boms()
        return self.ran

    def test_it_waits_for_the_last_open_work_order(self):
        for status in ("Not Started", "In Process", "Stopped"):
            self.order["status"] = status
            self.assertEqual(self.run_job(), [])
        self.order["status"] = "Completed"
        self.assertEqual(self.run_job(), [(BOM, "B-A")])

    def test_it_waits_for_the_last_open_subcontracting_order(self):
        self.order["status"] = "Completed"
        for status in OPEN_SUBCONTRACTING_STATUSES:
            self.subcontract["status"] = status
            self.assertEqual(self.run_job(), [], status)
        for status in ("Completed", "Closed"):
            self.subcontract["status"] = status
            self.assertEqual(self.run_job(), [(BOM, "B-A")], status)

    def test_it_waits_for_a_bom_that_uses_one_without_a_replacement(self):
        self.order["status"] = "Completed"
        top = {"name": "ERP-TOP", "item": "TOP", "docstatus": 1, "is_active": 1, "is_default": 1}
        self.frappe.tables["BOM"].append(top)
        self.frappe.tables["BOM Item"] = [
            {"parent": "ERP-TOP", "parenttype": "BOM", "bom_no": "ERP-1", "docstatus": 1}]
        self.assertEqual(self.run_job(), [(BOM, "B-A")])  # ERP-2 replaces it
        self.frappe.tables["BOM"].remove(self.new)
        self.frappe.tables[BOM].remove(self.new_plm)
        self.assertEqual(self.run_job(), [])
        top["is_active"] = 0
        self.assertEqual(self.run_job(), [(BOM, "B-A")])

    def test_a_draft_order_does_not_count(self):
        self.order.update(docstatus=0, status="Draft")
        self.assertEqual(self.run_job(), [(BOM, "B-A")])

    def test_it_waits_until_the_replacement_is_in_erpnext(self):
        self.order["status"] = "Completed"
        self.new_plm["erpnext_bom"] = None
        self.assertEqual(self.run_job(), [])

    def test_a_default_inactive_or_cancelled_bom_is_left_alone(self):
        self.order["status"] = "Completed"
        for change in ({"is_default": 1}, {"is_active": 0}, {"docstatus": 2}):
            self.old.update(dict({"is_default": 0, "is_active": 1, "docstatus": 1}, **change))
            self.assertEqual(self.run_job(), [], change)

    def test_the_bom_of_a_released_plm_bom_stays_active(self):
        self.order["status"] = "Completed"
        self.old_plm["state"] = "Released"
        self.assertEqual(self.run_job(), [])

    def test_nothing_runs_while_release_sync_is_off(self):
        self.order["status"] = "Completed"
        self.frappe.singles[("PLM Settings", "enable_release_sync")] = 0
        self.assertEqual(self.run_job(), [])

    def test_the_sync_deactivates_it(self):
        service = self.load("integration.service")
        self.jobs.run_one = lambda doctype, name: service.sync_bom(name)
        self.order["status"] = "Completed"
        self.jobs.retire_idle_boms()
        self.assertEqual((self.old["is_active"], self.new["is_active"]), (0, 1))

    def test_the_scheduler_runs_it_daily(self):
        self.assertIn(JOB, hooks.scheduler_events["daily_long"])
