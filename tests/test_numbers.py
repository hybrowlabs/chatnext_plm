# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Texts show a quantity in full (#619)."""
import unittest

from chatnext_plm.logic import impact, sync
from chatnext_plm.logic.numbers import quantity
from tests.fake_frappe import FrappeTest


class TestQuantity(FrappeTest):
    def test_all_digits_and_no_trailing_zeros(self):
        self.assertEqual([quantity(v) for v in (1500000, 1234567.0, 12345.678, 0.0004, 100, 0, 0.1 + 0.2)],
                         ["1500000", "1234567", "12345.678", "0.0004", "100", "0", "0.3"])

    def test_the_impact_summary(self):
        text = impact.format_summary({"item_count": 1, "stock": {"X": 1500000.0}, "open_work_orders": [
            {"name": "WO-1", "production_item": "X", "status": "In Process", "qty": 12345.678}]})
        self.assertIn("X: 1500000", text)
        self.assertIn("12345.678 remaining", text)

    def test_the_reason_a_part_cannot_be_obsolete(self):
        plan = sync.plan_item_obsolete({}, False, stock_qty=1500000.0)
        self.assertEqual(plan["blockers"], ["1500000 unit(s) on hand"])

    def test_the_planners_impact_page(self):
        rows = self.load("api.planner")._where({
            "row": "r1", "item_code": "P-1", "revision": "B", "uom": "Nos",
            "stock": [{"warehouse": "Stores", "qty": 1500000.0}],
            "work_orders": [{"name": "WO-1", "qty": 12345.678, "produced_qty": 0, "status": "Not Started"}]})
        self.assertEqual([r["quantity"] for r in rows], ["1500000 Nos", "12345.678 Nos"])


if __name__ == "__main__":
    unittest.main()
