# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""BOM comparison works on quantities per unit of the item, like Explode."""

import unittest

from tests.fake_frappe import FrappeTest


class TestCompareQuantity(FrappeTest):
    def setUp(self):
        super().setUp()
        self.report = self.load("chatnext_plm.report.plm_bom_compare.plm_bom_compare")

    def compare(self, old, new):
        """old and new are (BOM Quantity, line qty)."""
        self.frappe.tables["PLM BOM"] = [{"name": "A", "quantity": old[0]}, {"name": "B", "quantity": new[0]}]
        self.frappe.tables["PLM BOM Line"] = [
            {"parent": parent, "parenttype": "PLM BOM", "component": "P", "qty": qty, "idx": 1}
            for parent, qty in (("A", old[1]), ("B", new[1]))]
        return [(r["change"], r["detail"]) for r in self.report.compare("A", "B")]

    def test_a_changed_bom_quantity_is_a_changed_line_quantity(self):
        self.assertEqual(self.compare((1, 20), (10, 20)), [("Changed", "qty: 20.0 -> 2.0")])

    def test_scaling_the_whole_bom_is_no_change(self):
        self.assertEqual(self.compare((1, 2), (10, 20)), [])
        self.assertEqual(self.compare((3, 1), (6, 2)), [])
        self.assertEqual(self.compare((1, 0.1), (3, 0.3)), [])

    def test_a_bom_without_a_quantity_makes_one_unit(self):
        self.assertEqual(self.compare((None, 2), (0, 2)), [])


if __name__ == "__main__":
    unittest.main()
