# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The daily job that disables the Items of Obsolete parts once stock and open orders are gone (#893, #903)."""

import sys

from chatnext_plm import hooks
from chatnext_plm.logic.sync import OPEN_ORDER_QTY
from chatnext_plm.logic.sync_queue import MAX_ATTEMPTS
from tests.fake_frappe import FrappeTest

REVISION = "PLM Item Revision"


class TestDisableIdleItems(FrappeTest):
    def setUp(self):
        super().setUp()
        self.part = {"name": "P-A", "part_number": "P", "state": "Obsolete", "erpnext_item": "P",
                     "sync_status": "Failed", "sync_attempts": MAX_ATTEMPTS}
        self.item = {"name": "P", "disabled": 0, "plm_lifecycle_state": "Obsolete"}
        self.order = {"name": "WO-1", "production_item": "P", "docstatus": 1, "status": "Completed"}
        self.frappe.tables = {REVISION: [self.part], "Item": [self.item], "Work Order": [self.order],
                              "PLM Document Link": [], "File": []}
        self.stock, self.open = 0, {}
        self.frappe.db.sql = lambda *args, **kwargs: [{"actual_qty": self.stock, **self.open}]
        for name in ("chatnext_plm.sync_jobs", "chatnext_plm.integration.service"):
            sys.modules.pop(name, None)
        self.jobs, self.service = self.load("sync_jobs"), self.load("integration.service")

    def ran(self):
        found = []
        self.jobs.run_one = lambda doctype, name, spent=None: found.append((doctype, name, spent))
        self.jobs.disable_idle_items()
        return found

    def test_it_waits_until_the_stock_and_the_work_orders_are_gone(self):
        self.stock = 5
        self.assertEqual(self.ran(), [])
        self.stock, self.order["status"] = 0, "Stopped"
        self.assertEqual(self.ran(), [])
        self.order["status"] = "Completed"
        # The empty list keeps run_one from sending the message about ended retries every day.
        self.assertEqual(self.ran(), [(REVISION, "P-A", [])])

    def test_it_waits_until_the_open_orders_are_gone(self):
        for field in OPEN_ORDER_QTY:
            with self.subTest(field):
                self.open = {field: 2}
                self.assertEqual(self.ran(), [])
                self.open = {field: 0}
                self.assertEqual(len(self.ran()), 1)

    def test_an_open_purchase_order_keeps_the_item_enabled_and_is_named(self):
        self.open = {"ordered_qty": 10}
        self.assertEqual(self.service.obsolete_item_revision("P-A")["action"], "blocked")
        self.assertTrue(self.part["sync_error"].startswith("10 unit(s) on order from suppliers."))
        self.assertEqual(self.item["disabled"], 0)

    def test_an_active_bom_that_lists_the_item_keeps_it_enabled_and_is_named(self):
        bom = {"name": "ERP-TOP", "item": "TOP", "docstatus": 1, "is_active": 1}
        line = {"parent": "ERP-TOP", "parenttype": "BOM", "item_code": "P", "docstatus": 1}
        top = {"name": "TOP", "disabled": 0}
        self.frappe.tables.update({"BOM": [bom], "BOM Item": [line, dict(line)]})
        self.frappe.tables["Item"].append(top)
        self.assertEqual(self.ran(), [])
        error, = self.service.obsolete_item_revision("P-A")["errors"]
        self.assertTrue(error.startswith("These BOMs use it: ERP-TOP. Release new BOMs"), error)
        self.assertEqual((self.part["sync_error"], self.item["disabled"]), (error, 0))
        for row, change in ((bom, {"is_active": 0}), (bom, {"docstatus": 2}), (line, {"item_code": "Q"}),
                            (top, {"disabled": 1})):
            before = dict(row)
            row.update(change)
            self.frappe.tables["BOM Item"] = [line]
            with self.subTest(change):
                self.assertEqual(len(self.ran()), 1)
            row.update(before)
        self.assertEqual(self.ran(), [])

    def test_a_part_that_was_replaced_since_is_not_held_by_a_bom(self):
        self.frappe.tables.update({
            "BOM": [{"name": "ERP-TOP", "item": "TOP", "docstatus": 1, "is_active": 1}],
            "BOM Item": [{"parent": "ERP-TOP", "parenttype": "BOM", "item_code": "P", "docstatus": 1}]})
        self.frappe.tables["Item"].append({"name": "TOP", "disabled": 0})
        self.frappe.tables[REVISION].append({"name": "P-B", "part_number": "P", "state": "Released"})
        self.assertEqual(len(self.ran()), 1)

    def test_a_part_from_before_the_upgrade_is_run_once_to_stop_its_reordering(self):
        self.stock, self.item["plm_lifecycle_state"] = 5, "Released"
        self.assertEqual(len(self.ran()), 1)
        self.item["plm_lifecycle_state"] = "Obsolete"  # what the run leaves
        self.assertEqual(self.ran(), [])

    def test_the_query_reads_every_open_quantity(self):
        asked = []
        self.frappe.db.sql = lambda query, *args, **kwargs: asked.append(query) or [{"actual_qty": 0}]
        self.service.can_obsolete("P-A")
        for field in OPEN_ORDER_QTY:
            self.assertIn("sum(%s) as %s" % (field, field), asked[0])

    def test_only_a_failed_obsolete_part_without_retries_left_is_tried(self):
        for change in ({"state": "Released"}, {"sync_status": "Synced"}, {"sync_attempts": MAX_ATTEMPTS - 1},
                       {"erpnext_item": None}, {"erpnext_item": "deleted"}):
            before = dict(self.part)
            self.part.update(change)
            with self.subTest(change):
                self.assertEqual(self.ran(), [])
            self.part.update(before)
        self.assertEqual(len(self.ran()), 1)

    def test_a_part_that_was_replaced_since_needs_no_empty_stock(self):
        self.stock = 5
        self.frappe.tables[REVISION].append({"name": "P-B", "part_number": "P", "state": "Released"})
        self.assertEqual(len(self.ran()), 1)

    def test_nothing_runs_while_release_sync_is_off(self):
        self.frappe.singles[("PLM Settings", "enable_release_sync")] = 0
        self.assertEqual(self.ran(), [])

    def test_the_reason_says_that_the_item_is_disabled_later(self):
        self.stock = 5
        error, = self.service.obsolete_item_revision("P-A")["errors"]
        self.assertEqual(error, "5 unit(s) on hand. The daily job disables the Item once this clears")
        self.assertEqual((self.part["sync_error"], self.item["disabled"]), (error, 0))

    def test_the_scheduler_runs_it_daily(self):
        self.assertIn("chatnext_plm.sync_jobs.disable_idle_items", hooks.scheduler_events["daily_long"])
