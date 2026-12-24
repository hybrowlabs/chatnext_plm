# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""The planner reads one change's impact and the orders on old BOMs on their own screens (#453)."""
import unittest

from chatnext_plm.logic import persona
from tests.fake_frappe import FrappeTest
from tests.test_change_screens import page_of, resources, scripts


class TestPlannerPages(unittest.TestCase):
    def test_the_impact_page_reads_the_change_of_the_route(self):
        page = page_of("plm-impact")
        self.assertEqual(resources(page)["impact"], (
            "chatnext_plm.api.planner.get_impact", '{"eco": "{{ route.params.name }}"}'))

    def test_work_orders_open_in_erpnext(self):
        self.assertIn("/desk/work-order/", " ".join(scripts(page_of("plm-work-orders"))))

    def test_the_home_opens_both(self):
        found = " ".join(scripts(page_of("plm-planner-home")))
        self.assertIn("/plm/impact/", found)
        menu = persona.navigation(["PLM Planner"], [])
        self.assertIn("/plm/work-orders", [i["route"] for i in menu])


class TestImpactRows(FrappeTest):
    def test_one_row_per_warehouse_and_open_order(self):
        planner = self.load("api.planner")
        rows = planner._where({
            "row": "r1", "item_code": "P-1", "revision": "B", "uom": "Nos",
            "stock": [{"warehouse": "Stores", "qty": 340.0}],
            "work_orders": [{"name": "WO-1", "qty": 80.0, "produced_qty": None,
                             "status": "Not Started"}]})
        self.assertEqual([(r["where"], r["quantity"], r["detail"]) for r in rows],
                         [("Stores", "340 Nos", "on hand"), ("WO-1", "80 Nos", "Not Started")])


if __name__ == "__main__":
    unittest.main()
