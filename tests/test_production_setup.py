# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Operations and other production settings stay when PLM replaces an ERPNext BOM (#884)."""

import sys
import types
import unittest
from unittest import mock

from chatnext_plm.logic import custom_fields, production_setup
from tests.fake_frappe import FrappeTest, Row

PAYLOAD = {"item": "FG", "quantity": 1.0, "is_active": 1, "is_default": 1, "plm_bom": "B2",
           "items": [{"item_code": "RM", "qty": 3, "idx": 1}, {"item_code": "NEW", "qty": 1, "idx": 2}]}


def old_bom(**changes):
    return dict({
        "name": "ERP-1", "docstatus": 0, "item": "FG", "quantity": 1.0, "is_active": 0, "is_default": 0,
        "plm_bom": "B1", "company": "C", "currency": "EUR", "item_name": "Old name", "route": "old",
        "with_operations": 1, "routing": "R", "custom_line": "L2", "total_cost": 9, "__islocal": 1,
        "operations": [{"name": "x", "parent": "ERP-1", "operation": "Weld", "time_in_mins": 30}],
        "items": [{"item_code": "RM", "qty": 2, "operation": "Weld", "include_item_in_manufacturing": 0,
                   "rate": 5}],
    }, **changes)


class TestCarry(unittest.TestCase):
    def test_what_plm_does_not_hold_stays_and_what_it_holds_is_new(self):
        new = production_setup.carry(PAYLOAD, old_bom())
        self.assertEqual(new["operations"], [{"operation": "Weld", "time_in_mins": 30}])
        self.assertEqual((new["with_operations"], new["routing"], new["custom_line"]), (1, "R", "L2"))
        self.assertEqual((new["plm_bom"], new["is_active"], new["is_default"]), ("B2", 1, 1))
        self.assertFalse({"name", "docstatus", "company", "currency", "item_name", "route", "__islocal"} & set(new))
        self.assertEqual(new["items"], [
            {"item_code": "RM", "qty": 3, "idx": 1, "operation": "Weld", "include_item_in_manufacturing": 0},
            {"item_code": "NEW", "qty": 1, "idx": 2}])

    def test_each_line_of_an_item_used_twice_keeps_its_own_operation(self):
        payload = dict(PAYLOAD, items=[{"item_code": "RM"}] * 3)
        old = old_bom(items=[{"item_code": "RM", "operation": "Weld"}, {"item_code": "RM", "operation": "Paint"}])
        self.assertEqual([line["operation"] for line in production_setup.carry(payload, old)["items"]],
                         ["Weld", "Paint", "Paint"])

    def test_times_and_by_products_follow_the_quantity_of_the_bom(self):
        old = old_bom(
            operating_cost_per_bom_quantity=4,
            operations=[{"operation": "Weld", "time_in_mins": 30},
                        {"operation": "Setup", "time_in_mins": 30, "fixed_time": 1},
                        {"operation": "Bake", "time_in_mins": 30, "set_cost_based_on_bom_qty": 1},
                        {"operation": "Batch", "time_in_mins": 30}],
            secondary_items=[{"item_code": "Chips", "qty": 1, "stock_qty": 1, "cost_allocation_per": 5}])
        new = production_setup.carry(dict(PAYLOAD, quantity=10.0), old, lambda operation: operation == "Batch")
        self.assertEqual([row["time_in_mins"] for row in new["operations"]], [300, 30, 30, 30])
        self.assertEqual(new["secondary_items"],
                         [{"item_code": "Chips", "qty": 10, "stock_qty": 10, "cost_allocation_per": 5}])
        self.assertEqual(new["operating_cost_per_bom_quantity"], 40)

    def test_lines_that_belong_to_single_operations_are_not_guessed(self):
        self.assertIsNone(production_setup.problem(old_bom()))
        self.assertIn("semi-finished", production_setup.problem(old_bom(track_semi_finished_goods=1)))

    def test_a_copy_made_in_erpnext_keeps_its_plm_fields(self):
        fields = custom_fields.custom_fields()
        self.assertEqual({f["dt"] for f in fields if not f["no_copy"]}, {"BOM", "BOM Item"})
        self.assertEqual({f["no_copy"] for f in fields if f["dt"] == "Item"}, {1})


class TestMake(FrappeTest):
    def setUp(self):
        super().setUp()
        sys.modules.pop("chatnext_plm.integration.production_setup", None)
        self.module = self.load("integration.production_setup")
        self.frappe.tables = {"BOM": [], "PLM BOM": [
            {"name": "B1", "bom_type": None}, {"name": "B2"}, {"name": "E1", "bom_type": "Engineering"}]}
        self.frappe.get_message_log = lambda: []
        self.frappe.local = types.SimpleNamespace()
        self.frappe.defaults = types.SimpleNamespace(get_user_default=lambda key: "C")
        self.frappe.utils.strip_html = lambda text: text
        self.undone, self.made, self.refuse, self.refused_field = [], [], None, "operations"
        self.frappe.db.savepoint = lambda name: None
        self.frappe.db.rollback = lambda save_point: self.undone.append(save_point)
        self.frappe.copy_doc = lambda doc: Row(doc, as_dict=lambda: doc)
        self.frappe.get_doc = lambda *args: self.old if len(args) == 2 else self.new(args[0])
        self.old = old_bom()

    def new(self, values):
        def insert(**kwargs):
            if self.refuse and values.get(self.refused_field):
                raise self.frappe.ValidationError(self.refuse)
            self.made.append(values)
        return types.SimpleNamespace(insert=insert, submit=lambda: None)

    def test_the_new_bom_has_the_operations(self):
        self.assertIsNone(self.module.make(PAYLOAD, "ERP-1")[1])
        self.assertTrue(self.made[0]["operations"])

    def test_settings_erpnext_refuses_do_not_block_the_release(self):
        self.refuse = "Workstation W is gone"
        self.assertEqual(self.module.make(PAYLOAD, "ERP-1")[1], (self.module.EVERYTHING, "Workstation W is gone"))
        self.assertEqual(self.undone, [self.module.SAVEPOINT] * 2)
        self.assertEqual(self.made, [dict(PAYLOAD, doctype="BOM")])

    def test_a_disabled_routing_does_not_cost_the_operations(self):
        self.refuse, self.refused_field = "Routing R is disabled", "routing"
        self.assertEqual(self.module.make(PAYLOAD, "ERP-1")[1], (self.module.OPTIONAL, "Routing R is disabled"))
        [made] = self.made
        self.assertTrue(made["operations"])
        self.assertNotIn("routing", made)

    def test_settings_of_another_company_are_left_out(self):
        self.old["company"] = "D"
        self.assertIn("company D", self.module.make(PAYLOAD, "ERP-1")[1][1])
        self.assertNotIn("operations", self.made[0])

    def test_the_source_is_the_latest_of_the_same_type_whatever_its_flags(self):
        self.frappe.tables["BOM"] = [
            {"name": "ERP-E", "item": "FG", "docstatus": 1, "plm_bom": "E1"},
            {"name": "ERP-1", "item": "FG", "docstatus": 1, "plm_bom": "B1", "is_active": 0},
            {"name": "ERP-0", "item": "FG", "docstatus": 2, "plm_bom": "B2"}]
        self.assertEqual(self.module.source("FG", Row(name="B2")), "ERP-1")
        self.assertEqual(self.module.source("FG", Row(name="B2", erpnext_bom="ERP-0")), "ERP-0")
        self.assertIsNone(self.module.source("OTHER", Row(name="B2")))


class TestCopyMadeInErpnext(FrappeTest):
    def setUp(self):
        super().setUp()
        for name in ("service", "guards"):
            sys.modules.pop("chatnext_plm.integration." + name, None)
        self.guards = self.load("integration.guards")
        self.load("integration.service")
        self.queued = []
        triggers = types.SimpleNamespace(queue_release_sync=lambda boms: self.queued.extend(boms))
        for patcher in (
                mock.patch.dict(sys.modules, {"chatnext_plm.integration.triggers": triggers}),
                mock.patch.object(sys.modules["chatnext_plm.integration"], "triggers", triggers, create=True)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.old = {"name": "ERP-1", "docstatus": 1, "is_active": 1, "is_default": 0}
        self.plm = {"name": "B1", "item_revision": "FG-A", "state": "Released", "erpnext_bom": "ERP-1"}
        self.frappe.tables = {"BOM": [self.old, {"name": "ERP-2", "docstatus": 1, "is_default": 1}],
                              "PLM BOM": [self.plm], "PLM Item Revision": [{"name": "FG-A", "erpnext_item": "FG"}]}

    def submit(self):
        self.guards.bom_take_over(Row(name="ERP-2", plm_bom="B1"))
        return self.plm["erpnext_bom"]

    def test_a_new_version_takes_over_and_is_synced(self):
        self.assertEqual(self.submit(), "ERP-2")
        self.assertEqual((self.queued, self.old["is_active"]), (["B1"], 0))

    def test_open_work_orders_keep_the_old_version_active(self):
        self.frappe.tables["Work Order"] = [
            {"name": "WO-1", "docstatus": 1, "bom_no": "ERP-1", "status": "In Process"}]
        self.submit()
        self.assertEqual(self.old["is_active"], 1)

    def test_open_subcontracting_orders_keep_the_old_version_active(self):
        order = {"name": "SC-1", "docstatus": 1, "status": "Material Transferred"}
        self.frappe.tables.update({
            "Subcontracting Order": [order],
            "Subcontracting Order Item": [{"parent": "SC-1", "bom": "ERP-1", "docstatus": 1}]})
        self.assertEqual((self.submit(), self.old["is_active"]), ("ERP-2", 1))
        order["status"], self.plm["erpnext_bom"] = "Completed", "ERP-1"
        self.assertEqual((self.submit(), self.old["is_active"]), ("ERP-2", 0))

    def test_an_alternative_takes_over_only_from_a_cancelled_bom(self):
        self.frappe.tables["BOM"][1]["is_default"] = 0
        self.assertEqual(self.submit(), "ERP-1")
        self.old["docstatus"] = 2
        self.assertEqual(self.submit(), "ERP-2")

    def test_the_bom_of_an_older_revision_is_left_alone(self):
        self.plm["state"] = "Obsolete"
        self.assertEqual((self.submit(), self.queued), ("ERP-1", []))

    def test_the_sync_itself_does_not_take_over(self):
        self.frappe.flags[self.guards.SYNC_FLAG] = True
        self.assertEqual((self.submit(), self.queued), ("ERP-1", []))

    def test_a_copy_for_another_item_loses_the_link(self):
        for item, kept in (("FG", "B1"), ("FG-RED", None)):
            doc = Row(item=item, plm_bom="B1", is_new=lambda: True)
            self.guards.bom_forget_other_item(doc)
            self.assertEqual(doc.plm_bom, kept)


if __name__ == "__main__":
    unittest.main()
