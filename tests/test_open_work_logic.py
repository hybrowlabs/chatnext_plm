# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
import datetime
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from chatnext_plm.logic import open_work  # noqa: E402

NOW = datetime.datetime(2026, 2, 10)


class TestOpenWork(unittest.TestCase):
    def test_open_ecos(self):
        ecos = [
            {"name": "E1", "state": "Released", "modified": NOW},
            {"name": "E2", "state": "In Approval", "modified": datetime.datetime(2026, 2, 1)},
            {"name": "E3", "state": "Draft", "modified": datetime.datetime(2026, 2, 9)},
        ]
        rows = open_work.open_eco_rows(ecos, NOW)
        self.assertEqual([(r["eco"], r["age_days"]) for r in rows], [("E2", 9), ("E3", 1)])

    def test_superseded(self):
        wos = [
            {"name": "W1", "bom_no": "B-1", "status": "In Process"},
            {"name": "W2", "bom_no": "B-1", "status": "Completed"},
            {"name": "W3", "bom_no": "B-2", "status": "Not Started"},
            {"name": "W4", "bom_no": "B-9", "status": "Not Started"},
        ]
        rows = open_work.superseded_work_orders(
            wos, {"B-1": "P1", "B-2": "P2"}, {"P1"})
        self.assertEqual([r["work_order"] for r in rows], ["W1"])

    def test_plan_lines_with_quantity_to_order_on_a_superseded_bom(self):
        line = {"parent": "PP-1", "item_code": "TOP", "bom_no": "B-1", "planned_qty": 10, "ordered_qty": 0}
        sub = {"parent": "PP-1", "production_item": "SUB", "bom_no": "B-1", "qty": 5, "ordered_qty": 2,
               "type_of_manufacturing": "In House"}
        lines = open_work.lines_to_order(
            [line, dict(line, ordered_qty=10), dict(line, bom_no=None), dict(line, bom_no="B-2")],
            [sub, dict(sub, type_of_manufacturing="Material Request"), dict(sub, qty=0.3, ordered_qty=0.1 + 0.2)])
        rows = open_work.superseded_plan_lines(lines, {"PP-1": "Submitted"}, {"B-1": "P1", "B-2": "P2"}, {"P1"})
        self.assertEqual([(r["production_item"], r["qty"], r["plm_bom"], r["status"]) for r in rows],
                         [("SUB", 3, "P1", "Submitted"), ("TOP", 10, "P1", "Submitted")])


if __name__ == "__main__":
    unittest.main()
