# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""The planner reads one change's impact and the orders on old BOMs on their own screens (#453)."""
import unittest

from chatnext_plm.logic import persona
from tests.fake_frappe import FrappeTest
from tests.test_change_screens import page_of, resources, scripts
from tests.test_studio_app import blocks


class TestPlannerPages(unittest.TestCase):
    def test_the_impact_page_reads_the_change_of_the_route(self):
        page = page_of("plm-impact")
        self.assertEqual(resources(page)["impact"], (
            "chatnext_plm.api.planner.get_impact", '{"eco": "{{ route.params.name }}"}'))

    def test_one_button_saves_the_decision_of_every_part(self):
        page = page_of("plm-impact")
        save, = [b for b in blocks(page) if b["componentName"] == "Button"
                 and b["componentProps"].get("label") == "Save decision"]
        # The foot bar on phones holds a copy of it, which test_phone_shell checks.
        self.assertEqual(save["componentProps"]["variant"], "solid")
        self.assertIn("!impact.data?.items?.filter(", save["componentProps"]["disabled"])
        choice, = [b for b in blocks(page) if b["componentName"] == "Select"]
        # Choosing saves nothing by itself.
        self.assertNotIn("call(", choice["componentEvents"]["update:modelValue"]["script"])

    def test_a_change_that_cannot_load_shows_no_decision_heading(self):
        side, = [b for b in blocks(page_of("plm-impact"))
                 if any(c.get("componentProps", {}).get("text") == "Stock decision" for c in b.get("children", []))]
        self.assertEqual(side["visibilityCondition"], "impact.data")

    def test_work_orders_open_in_erpnext(self):
        self.assertIn("/desk/work-order/", " ".join(scripts(page_of("plm-work-orders"))))

    def test_work_orders_show_as_table_gantt_or_calendar(self):
        parts = {b["componentName"]: b for b in blocks(page_of("plm-work-orders"))}
        self.assertEqual([o["value"] for o in parts["TabButtons"]["componentProps"]["options"]],
                         ["Table", "Gantt", "Calendar"])
        self.assertEqual(parts["GanttChart"]["componentProps"], {
            "rows": "{{ orders.data?.rows || [] }}", "route": "/desk/work-order/"})
        # A Work Order stands on the day it starts.
        events = parts["Calendar"]["componentProps"]["events"]
        self.assertIn("r.name + ' starts', fromDate: r.starts_on", events)

    def test_upcoming_changes_open_their_impact_from_every_view(self):
        page = page_of("plm-upcoming")
        self.assertEqual(resources(page)["upcoming"][0],
                         "chatnext_plm.api.planner.get_upcoming_releases")
        parts = {b["componentName"]: b for b in blocks(page)}
        self.assertEqual(parts["GanttChart"]["componentProps"]["route"], "/plm/impact/")
        self.assertIn("fromDate: r.lands_on", parts["Calendar"]["componentProps"]["events"])
        self.assertEqual(" ".join(scripts(page)).count("'/plm/impact/' + "), 2)  # a row, an event

    def test_no_work_order_is_not_said_to_who_may_not_read_them(self):
        page = page_of("plm-work-orders")
        (empty,) = [b for b in blocks(page) if "No open Work Order uses a replaced BOM" in
                    [(c.get("componentProps") or {}).get("text") for c in b.get("children") or []]]
        self.assertEqual(empty["visibilityCondition"],
                         "orders.data?.can_read_work_orders && !orders.data?.rows?.length")

    def test_the_home_says_when_it_shows_only_some_of_the_lines(self):
        titles = [str((b.get("componentProps") or {}).get("text")) for b in
                  blocks(page_of("plm-planner-home"))]
        title, = [t for t in titles if t.startswith("Changes hitting stock or production")]
        self.assertIn("planner.data?.changes_total > planner.data?.changes?.length ?", title)

    def test_the_home_shows_no_count_of_orders_the_planner_may_not_read(self):
        values = [(b.get("componentProps") or {}).get("text")
                  for b in blocks(page_of("plm-planner-home"))]
        self.assertIn("{{ planner.data?.on_old_bom ?? '–' }}", values)
        self.assertIn("{{ planner.data?.needs_decision ?? 0 }}", values)

    def test_the_home_opens_both(self):
        found = " ".join(scripts(page_of("plm-planner-home")))
        self.assertIn("/plm/impact/", found)
        menu = persona.navigation(["PLM Planner"], [])
        self.assertEqual([i["route"] for i in menu],
                         ["/plm/planner", "/plm/work-orders", "/plm/upcoming"])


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
