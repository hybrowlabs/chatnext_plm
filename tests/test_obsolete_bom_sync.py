# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Make Obsolete on a PLM BOM retires the ERPNext BOM it created."""

import sys

from tests.fake_frappe import FrappeTest, Row
from tests.test_release_triggers import BOM, Saved


class TestObsoleteBomSync(FrappeTest):
    def setUp(self):
        super().setUp()
        self.orders = 0
        self.frappe.tables = {
            BOM: [{"name": "B1", "item_revision": "P-A", "state": "Obsolete", "erpnext_bom": "ERP-1"}],
            "BOM": [{"name": "ERP-1", "item": "P", "docstatus": 1, "is_active": 1, "is_default": 1}],
            "Item": [{"name": "P", "default_bom": "ERP-1"}],
        }
        self.frappe.db.count = lambda *a, **k: self.orders
        self.frappe.db.get_single_value = lambda doctype, field: None
        self.frappe.get_doc = lambda doctype, name: Row(
            next(r for r in self.frappe.tables[doctype] if r["name"] == name))
        for name in ("service", "guards", "triggers"):
            sys.modules.pop("chatnext_plm.integration." + name, None)
        self.service = self.load("integration.service")

    def row(self, doctype):
        return self.frappe.tables[doctype][0]

    def test_the_erpnext_bom_is_deactivated_and_no_longer_the_default(self):
        self.assertEqual(self.service.sync_bom("B1")["action"], "update")
        self.assertEqual((self.row("BOM")["is_active"], self.row("BOM")["is_default"]), (0, 0))
        self.assertIsNone(self.row("Item")["default_bom"])
        self.assertEqual(self.row(BOM)["sync_status"], "Synced")

    def test_open_work_orders_keep_it_active_until_they_finish(self):
        self.orders = 2
        self.assertEqual(self.service.sync_bom("B1")["action"], "blocked")
        self.assertEqual((self.row("BOM")["is_active"], self.row("BOM")["is_default"]), (1, 0))
        self.assertIsNone(self.row("Item")["default_bom"])
        self.assertEqual(self.row(BOM)["sync_status"], "Failed")
        self.orders = 0
        self.service.sync_bom("B1")
        self.assertEqual(self.row("BOM")["is_active"], 0)
        self.assertEqual(self.row(BOM)["sync_status"], "Synced")

    def test_an_open_subcontracting_order_keeps_it_active_and_is_named(self):
        order = {"name": "SC-1", "docstatus": 1, "status": "Material Transferred"}
        self.frappe.tables.update({
            "Subcontracting Order": [order],
            "Subcontracting Order Item": [{"parent": "SC-1", "bom": "ERP-1", "docstatus": 1}]})
        self.frappe.db.count = lambda doctype, filters: len(self.frappe.get_all(doctype, filters=filters))
        self.assertEqual(self.service.sync_bom("B1")["errors"], ["1 open Subcontracting Order(s) use this BOM"])
        self.assertEqual((self.row("BOM")["is_active"], self.row("BOM")["is_default"]), (1, 0))
        order["status"] = "Closed"
        self.service.sync_bom("B1")
        self.assertEqual(self.row("BOM")["is_active"], 0)

    def used_by(self, **parent):
        self.frappe.tables["BOM"].append(dict({"name": "ERP-TOP", "item": "TOP", "docstatus": 1, "is_active": 1}, **parent))
        self.frappe.tables["BOM Item"] = [
            {"parent": "ERP-TOP", "parenttype": "BOM", "bom_no": "ERP-1", "docstatus": 1}]
        return self.frappe.tables["BOM"][-1]

    def test_a_bom_that_uses_it_keeps_it_active_and_is_named(self):
        top = self.used_by()
        error, = self.service.sync_bom("B1")["errors"]
        self.assertIn("ERP-TOP", error)
        self.assertEqual((self.row("BOM")["is_active"], self.row("BOM")["is_default"]), (1, 0))
        self.assertEqual((self.row(BOM)["sync_status"], self.row(BOM)["sync_error"]), ("Failed", error))
        self.assertIsNone(self.row("Item")["default_bom"])
        top["is_active"] = 0
        self.assertEqual(self.service.sync_bom("B1")["action"], "update")
        self.assertEqual((self.row("BOM")["is_active"], self.row(BOM)["sync_status"]), (0, "Synced"))

    def test_a_semi_finished_operation_that_uses_it_counts_too(self):
        self.used_by()
        self.frappe.tables["BOM Operation"] = self.frappe.tables.pop("BOM Item")
        self.assertEqual(self.service.sync_bom("B1")["action"], "blocked")

    def test_an_active_subcontracting_bom_keeps_it_active(self):
        row = {"name": "SB-1", "finished_good_bom": "ERP-1", "is_active": 1}
        self.frappe.tables["Subcontracting BOM"] = [row]
        self.assertIn("SB-1", self.service.sync_bom("B1")["errors"][0])
        self.assertEqual(self.row("BOM")["is_active"], 1)
        row["is_active"] = 0
        self.service.sync_bom("B1")
        self.assertEqual(self.row("BOM")["is_active"], 0)

    def test_erpnext_moves_the_users_of_a_replaced_bom_so_they_do_not_count(self):
        self.used_by()
        self.frappe.tables[BOM].append({"name": "B2", "item_revision": "P-B", "state": "Released", "erpnext_bom": "ERP-2"})
        self.frappe.tables["BOM"].append({"name": "ERP-2", "item": "P", "docstatus": 1, "is_active": 1,
                                          "is_default": 1, "plm_bom": "B2"})
        self.assertEqual(self.service.sync_bom("B1")["action"], "update")
        self.assertEqual(self.row("BOM")["is_active"], 0)

    def test_a_long_list_is_cut(self):
        self.assertEqual(self.service._listed(list("abcde")), "a, b, c, d, e")
        self.assertEqual(self.service._listed(list("abcdefg")), "a, b, c, d, e and 2 more")

    def test_a_stopped_work_order_can_be_resumed_so_it_keeps_the_bom_active(self):
        for status, active in (("Stopped", 1), ("Completed", 0)):
            self.frappe.db.count = lambda doctype, filters, status=status: int(status in filters["status"][1])
            self.service.sync_bom("B1")
            self.assertEqual(self.row("BOM")["is_active"], active, status)

    def test_another_default_on_the_item_is_left_alone(self):
        self.row("Item")["default_bom"] = "ERP-2"
        self.service.sync_bom("B1")
        self.assertEqual(self.row("Item")["default_bom"], "ERP-2")

    def test_a_bom_that_never_reached_erpnext_needs_nothing(self):
        self.row(BOM)["erpnext_bom"] = None
        self.assertEqual(self.service.sync_bom("B1")["action"], "noop")
        self.assertEqual(self.row(BOM)["sync_status"], "Synced")

    def test_a_cancelled_erpnext_bom_is_not_written_to(self):
        self.row("BOM")["docstatus"] = 2
        self.assertEqual(self.service.sync_bom("B1")["action"], "noop")
        self.assertEqual(self.row("BOM")["is_active"], 1)
        self.assertEqual(self.row(BOM)["sync_status"], "Synced")

    def test_making_a_synced_bom_obsolete_queues_it(self):
        triggers = self.load("integration.triggers")
        triggers.on_state_change(Saved(BOM, "Released", name="B1", state="Obsolete", erpnext_bom="ERP-1"))
        triggers.on_state_change(Saved(BOM, "Released", name="B2", state="Obsolete", erpnext_bom=None))
        self.assertEqual([job["boms"] for job in self.frappe.enqueued], [["B1"]])
