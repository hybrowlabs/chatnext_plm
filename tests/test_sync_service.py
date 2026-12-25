# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""The service applies Item and BOM plans to ERPNext, and only once."""

import sys
import types
from unittest import mock

from tests.fake_frappe import FrappeTest, Row

REVISION, BOM = "PLM Item Revision", "PLM BOM"


class Record(Row):
    def __init__(self, store, values):
        super().__init__(values)
        self.__dict__["store"] = store

    def as_dict(self):
        return dict(self)

    def insert(self, **kwargs):
        doctype = self["doctype"]
        self.setdefault("name", self.get("item_code") or "ERP-%s-%d" % (doctype, len(self.__dict__["store"][doctype])))
        self.__dict__["store"][doctype].append(self)

    def save(self, **kwargs):
        pass

    def submit(self):
        self["docstatus"] = 1


class TestSyncService(FrappeTest):
    def setUp(self):
        super().setUp()
        sys.modules.pop("chatnext_plm.integration.service", None)
        sys.modules.pop("chatnext_plm.integration.guards", None)
        self.frappe.tables = self.store = {
            REVISION: [self.revision("FG-A", "FG"), self.revision("RM-A", "RM", erpnext_item="RM")],
            BOM: [{"name": "B1", "item_revision": "FG-A", "state": "Released", "quantity": 1,
                   "lines": [{"component": "RM-A", "qty": 2, "uom": "Nos", "scrap_percent": 5}]}],
            "Item": [], "BOM": [], "Work Order": [],
        }
        self.frappe.db.sql = lambda *a, **k: [[0]]
        self.frappe.get_doc = self.get_doc
        self.service = self.load("integration.service")

    @staticmethod
    def revision(name, part, **extra):
        return dict({"name": name, "part_number": part, "revision": "A", "state": "Released",
                     "title": part, "item_group": "Products", "stock_uom": "Nos"}, **extra)

    def get_doc(self, doctype, name=None):
        if isinstance(doctype, dict):
            return Record(self.store, doctype)
        row = next(r for r in self.store[doctype] if r["name"] == name)
        record = Record(self.store, row)
        record.update = lambda values, r=row: r.update(values)
        return record

    def status(self, doctype, name):
        return self.frappe.db.get_value(doctype, name, ["sync_status", "sync_error"], as_dict=True)

    def test_item_is_created_once_and_linked(self):
        self.assertEqual(self.service.sync_item_revision("FG-A")["action"], "create")
        self.assertEqual(self.service.sync_item_revision("FG-A")["action"], "noop")
        self.assertEqual([i["item_code"] for i in self.store["Item"]], ["FG"])
        self.assertEqual(self.store[REVISION][0]["erpnext_item"], "FG")
        self.assertEqual(self.status(REVISION, "FG-A").sync_status, "Synced")

    def add_template_and_variant(self):
        self.store[REVISION] += [
            self.revision("TEE-A", "TEE", is_template=1, attributes="Colour\nSize"),
            self.revision("TEE-R-L-A", "TEE-R-L", variant_of="TEE",
                          attribute_values='{"Colour": "Red", "Size": "L"}')]

    def test_template_and_variant_become_erpnext_template_and_variant(self):
        self.add_template_and_variant()
        self.service.sync_item_revision("TEE-A")
        self.service.sync_item_revision("TEE-R-L-A")
        template, variant = self.store["Item"]
        self.assertEqual(template["has_variants"], 1)
        self.assertEqual(template["attributes"], [{"attribute": "Colour"}, {"attribute": "Size"}])
        self.assertEqual(variant["variant_of"], "TEE")
        self.assertEqual(variant["attributes"], [{"attribute": "Colour", "attribute_value": "Red"},
                                                 {"attribute": "Size", "attribute_value": "L"}])
        self.assertEqual(self.service.sync_item_revision("TEE-A")["action"], "noop")
        self.assertEqual(self.service.sync_item_revision("TEE-R-L-A")["action"], "noop")

    def test_a_variant_waits_for_its_template_item(self):
        self.add_template_and_variant()
        self.assertEqual(self.service.sync_item_revision("TEE-R-L-A")["action"], "blocked")
        self.assertEqual(self.store["Item"], [])
        self.assertIn("Template", self.status(REVISION, "TEE-R-L-A").sync_error)

    def test_attribute_rows_are_not_rewritten_on_an_existing_item(self):
        self.add_template_and_variant()
        self.service.sync_item_revision("TEE-A")
        self.store[REVISION][-2]["title"] = "Tee shirt"
        result = self.service.sync_item_revision("TEE-A")
        self.assertEqual(result["action"], "update")
        self.assertNotIn("attributes", result["values"])
        self.assertNotIn("has_variants", result["values"])

    def test_an_item_plm_does_not_manage_is_left_alone(self):
        self.store["Item"].append({"name": "FG", "item_code": "FG", "description": "Hand made"})
        self.assertEqual(self.service.sync_item_revision("FG-A")["action"], "blocked")
        self.assertEqual(self.store["Item"], [{"name": "FG", "item_code": "FG", "description": "Hand made"}])
        self.assertEqual(self.status(REVISION, "FG-A").sync_status, "Failed")

    def test_bom_waits_for_the_parent_item(self):
        self.assertEqual(self.service.sync_bom("B1")["action"], "blocked")
        self.assertEqual(self.store["BOM"], [])
        self.assertIn("Parent item", self.status(BOM, "B1").sync_error)

    def test_bom_is_submitted_once_with_resolved_lines(self):
        self.service.sync_item_revision("FG-A")
        self.assertEqual(self.service.sync_released_boms(["B1"])["B1"]["action"], "create")
        self.assertEqual(self.service.sync_bom("B1")["action"], "noop")
        (bom,) = self.store["BOM"]
        self.assertEqual((bom["item"], bom["docstatus"], bom["plm_bom"]), ("FG", 1, "B1"))
        self.assertEqual([(l["item_code"], l["qty"], l["plm_scrap_percent"]) for l in bom["items"]],
                         [("RM", 2.0, 5.0)])
        self.assertEqual(self.store[BOM][0]["erpnext_bom"], bom["name"])

    def stock_component(self, general=None, **item):
        """RM as an Item stocked in Kg, and ERPNext's general conversion to it."""
        self.store["Item"].append(dict({"name": "RM", "stock_uom": "Kg", "is_stock_item": 1}, **item))
        module = types.ModuleType("erpnext.stock.doctype.item.item")
        module.get_uom_conv_factor = lambda uom, stock_uom: general
        parts = module.__name__.split(".")
        stubs = {".".join(parts[:i]): types.ModuleType(parts[i - 1]) for i in range(1, len(parts))}
        patcher = mock.patch.dict(sys.modules, {**stubs, module.__name__: module})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.service.sync_item_revision("FG-A")

    def factor(self):
        self.assertEqual(self.service.sync_bom("B1")["action"], "create")
        return self.store["BOM"][0]["items"][0]["conversion_factor"]

    def own_unit(self, parent, factor):
        self.store.setdefault("UOM Conversion Detail", []).append(
            {"parenttype": "Item", "parent": parent, "uom": "Nos", "conversion_factor": factor})

    def test_a_line_erpnext_cannot_convert_stops_the_sync_until_it_can(self):
        self.stock_component()
        self.assertEqual(self.service.sync_bom("B1")["action"], "blocked")
        self.assertEqual(self.store["BOM"], [])
        self.assertIn("RM from Nos to Kg", self.status(BOM, "B1").sync_error)
        self.own_unit("RM", 0.5)
        self.assertEqual(self.factor(), 0.5)

    def test_the_units_of_the_item_come_before_the_general_ones(self):
        self.stock_component(general=3.0)
        self.assertEqual(self.service.unit_conversion("Nos", "RM"), (3.0, "Kg"))
        self.own_unit("RM", 0.5)
        self.assertEqual(self.factor(), 0.5)

    def test_a_variant_uses_the_units_of_a_template_stocked_alike(self):
        self.stock_component(variant_of="T")
        self.own_unit("T", 0.5)
        template = {"name": "T", "stock_uom": "Gram"}
        self.store["Item"].append(template)
        self.assertEqual(self.service.unit_conversion("Nos", "RM"), (None, "Kg"))
        template["stock_uom"] = "Kg"
        self.assertEqual(self.factor(), 0.5)

    def test_an_item_without_stock_needs_no_conversion(self):
        self.stock_component(is_stock_item=0)
        self.assertEqual(self.factor(), 1.0)

    def test_adjust_qty_rounds_up_for_whole_number_units(self):
        self.store["UOM"] = [{"name": "Nos", "must_be_whole_number": 1}]
        self.frappe.singles[("PLM Settings", "scrap_sync_mode")] = "Adjust Qty"
        self.service.sync_item_revision("FG-A")
        self.service.sync_bom("B1")
        self.assertEqual(self.store["BOM"][0]["items"][0]["qty"], 3.0)

    def test_a_new_bom_retires_the_previous_default(self):
        self.service.sync_item_revision("FG-A")
        self.store["BOM"].append({"name": "OLD", "item": "FG", "is_default": 1, "is_active": 1,
                                  "docstatus": 1, "plm_bom": "B0"})
        self.service.sync_bom("B1")
        old = self.store["BOM"][0]
        self.assertEqual((old["is_default"], old["is_active"]), (0, 0))
