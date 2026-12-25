# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Explode divides line quantities by the number of units each BOM makes."""

import sys
import types
import unittest

from tests.fake_frappe import FrappeTest, Row


class Line(Row):
    """A child row."""

    def as_dict(self):
        return Row(self)


class TestExplodeQuantity(FrappeTest):
    def setUp(self):
        super().setUp()
        model = types.ModuleType("frappe.model")
        document = types.ModuleType("frappe.model.document")
        document.Document = object
        sys.modules.update({"frappe.model": model, "frappe.model.document": document})
        self.controller = self.load("chatnext_plm.doctype.plm_bom.plm_bom")
        self.frappe.roles = ["PLM Engineer"]
        self.frappe.tables["PLM BOM"] = [
            {"name": "BOM-A", "item_revision": "A", "bom_type": "Manufacturing", "state": "Released"},
            {"name": "BOM-S", "item_revision": "S", "bom_type": "Manufacturing", "state": "Released"}]
        self.frappe.tables["PLM BOM Line"] = [self.line("BOM-A", "S", 20), self.line("BOM-S", "P", 8)]

    def line(self, parent, component, qty):
        return {"parent": parent, "parenttype": "PLM BOM", "component": component, "qty": qty, "idx": 1}

    def explode(self, root_quantity, sub_quantity, qty=1):
        self.frappe.tables["PLM BOM"][1]["quantity"] = sub_quantity
        doc = Row(item_revision="A", quantity=root_quantity, lines=[Line(self.line("BOM-A", "S", 20))],
                  check_permission=lambda ptype: None)
        self.frappe.get_doc = lambda doctype, name: doc
        return [(r["component"], r["qty"]) for r in self.controller.explode("BOM-A", qty)]

    def test_totals_are_per_unit_of_the_item_at_every_level(self):
        self.assertEqual(self.explode(10, 4), [("S", 2.0), ("P", 4.0)])
        self.assertEqual(self.explode(10, 4, qty=5), [("S", 10.0), ("P", 20.0)])

    def test_a_bom_without_a_quantity_makes_one_unit(self):
        self.assertEqual(self.explode(None, 0), [("S", 20.0), ("P", 160.0)])

    def test_the_form_says_where_a_long_list_stops(self):
        said = []
        self.frappe.msgprint = lambda message, **kwargs: said.append(message)
        self.explode(1, 1)
        self.assertEqual(said, [])
        self.controller.MAX_EXPLODE_ROWS = 1
        self.assertEqual(self.explode(1, 1), [("S", 20.0)])
        self.assertIn("stops at level 1", said[0])

    def test_a_cycle_in_stored_boms_is_reported_instead_of_followed(self):
        self.frappe.tables["PLM BOM Line"].append(self.line("BOM-S", "A", 1))
        with self.assertRaisesRegex(self.frappe.ValidationError, "(?i)cycle"):
            self.explode(1, 1)

    def explode_levels(self, count):
        """Explode A, with one part on each of count levels."""
        parts = ["S"] + ["S%d" % n for n in range(count - 1)]
        self.frappe.tables["PLM BOM Line"] = [self.line("BOM-" + a, b, 1) for a, b in zip(parts, parts[1:])]
        self.frappe.tables["PLM BOM"] += [
            {"name": "BOM-" + p, "item_revision": p, "bom_type": "Manufacturing", "state": "Released"}
            for p in parts[1:]]
        return self.explode(1, 1)

    def test_fifty_levels_are_listed(self):
        self.assertEqual(len(self.explode_levels(50)), 50)

    def test_a_bom_that_is_too_deep_is_refused_in_words(self):
        with self.assertRaisesRegex(self.frappe.ValidationError, "deeper than 50 levels"):
            self.explode_levels(51)


if __name__ == "__main__":
    unittest.main()
