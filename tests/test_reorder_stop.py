# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""ERPNext does not order more of an obsolete part while its last stock is used up (#907)."""
import sys

from tests.fake_frappe import FrappeTest, Row

REVISION = "PLM Item Revision"


def level(warehouse="Stores", at=10, qty=50, kind="Purchase"):
    return Row(warehouse=warehouse, warehouse_group=warehouse, warehouse_reorder_level=at,
               warehouse_reorder_qty=qty, material_request_type=kind, name="row-" + warehouse)


class Item(Row):
    def append(self, table, row):
        self.setdefault(table, []).append(Row(row))

    def save(self, **kwargs):
        self["saves"] = self.get("saves", 0) + 1

    def add_comment(self, kind, text):
        self.setdefault("comments", []).append(text)


class TestReorderStop(FrappeTest):
    def setUp(self):
        super().setUp()
        self.item = Item(name="P", disabled=0, plm_lifecycle_state="Released", reorder_levels=[level()])
        self.template = Item(name="T", reorder_levels=[level()])
        self.part = {"name": "P-A", "part_number": "P", "state": "Obsolete", "erpnext_item": "P"}
        self.frappe.tables = {REVISION: [self.part], "Item": [self.item, self.template], "Work Order": [],
                              "PLM Document Link": [], "File": []}
        docs = {"P": self.item, "T": self.template, "P-A": Row(self.part)}
        self.frappe.get_doc = lambda doctype, name: docs[name]
        self.stock = 5
        self.frappe.db.sql = lambda *args, **kwargs: [{"actual_qty": self.stock}]
        for name in ("reorder", "service"):
            sys.modules.pop("chatnext_plm.integration." + name, None)
        self.service = self.load("integration.service")

    def levels(self):
        return [(r.warehouse, r.warehouse_reorder_level, r.warehouse_reorder_qty) for r in self.item.reorder_levels]

    def sync(self):
        return self.service.obsolete_item_revision("P-A")["action"]

    def test_the_levels_are_zero_and_the_comment_names_the_old_ones(self):
        self.item.reorder_levels.append(level("A <b>", 0, 7.5, "Manufacture"))
        self.assertEqual(self.sync(), "blocked")
        self.assertEqual(self.levels(), [("Stores", 0, 0), ("A <b>", 0, 0)])
        self.assertEqual((self.item.disabled, self.item.plm_lifecycle_state), (0, "Obsolete"))
        (comment,) = self.item.comments
        self.assertIn("Stores: level 10, quantity 50, Purchase<br>A &lt;b&gt;: level 0, quantity 7.5, Manufacture",
                      comment)
        self.assertEqual(self.part["sync_status"], "Failed")

    def test_levels_that_a_person_sets_again_stay(self):
        self.sync()
        self.item["reorder_levels"] = [level()]
        self.sync()
        self.assertEqual(self.levels(), [("Stores", 10, 50)])
        self.assertEqual((self.item.saves, len(self.item.comments)), (1, 1))

    def test_a_variant_does_not_fall_back_on_the_levels_of_its_template(self):
        self.item.update(reorder_levels=[], variant_of="T")
        self.sync()
        self.assertEqual(self.levels(), [("Stores", 0, 0)])
        self.assertIsNone(self.item.reorder_levels[0].name)  # a row of its own
        self.assertEqual(self.template.reorder_levels[0].warehouse_reorder_level, 10)

    def test_no_levels_no_comment(self):
        self.item["reorder_levels"] = []
        self.sync()
        self.assertEqual((self.item.plm_lifecycle_state, self.item.get("comments")), ("Obsolete", None))

    def test_an_item_that_is_disabled_at_once_keeps_its_levels(self):
        self.stock = 0
        self.assertEqual(self.sync(), "update")
        self.assertEqual((self.item.disabled, self.levels()), (1, [("Stores", 10, 50)]))
