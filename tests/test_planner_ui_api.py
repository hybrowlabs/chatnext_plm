# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""What the planner screens of docs/12 ask for (#318)."""

from tests.fake_frappe import FrappeTest


class TestPlannerScreens(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.roles = ["PLM Planner"]
        line = {"parent": "E1", "parenttype": "PLM ECO", "disposition_of_stock": None}
        self.frappe.tables.update({
            "PLM ECO": [{"name": "E1", "title": "Thicker plate", "state": "Approved",
                         "effective_date": "2026-01-25"},
                        {"name": "E2", "title": "Later", "state": "Submitted",
                         "effective_date": "2026-03-01"},
                        {"name": "E3", "title": "Done", "state": "Released",
                         "effective_date": "2026-01-01"}],
            "PLM ECO Item": [dict(line, name="L1", item_revision_from="P-A"),
                             dict(line, name="L2", item_revision_from="Q-A")],
            "PLM Item Revision": [{"name": "P-A", "part_number": "P", "revision": "A"},
                                  {"name": "Q-A", "part_number": "Q", "revision": "B"}],
            "Item": [{"name": "P", "stock_uom": "Nos"}],
            "Work Order": [
                {"name": "WO-1", "production_item": "P", "status": "In Process", "qty": 40,
                 "produced_qty": 10, "bom_no": "BOM-P",
                 "planned_start_date": "2001-01-25 08:00:00", "planned_end_date": "2001-02-03 08:00:00"},
                {"name": "WO-2", "production_item": "P", "status": "Completed", "qty": 5}],
            "Bin": [{"item_code": "P", "warehouse": "Stores", "actual_qty": 340},
                    {"item_code": "P", "warehouse": "Empty", "actual_qty": 0}],
            "BOM": [{"name": "BOM-P", "plm_bom": "PB"}],
            "PLM BOM": [{"name": "PB", "state": "Obsolete"}]})
        self.api = self.load("api.planner")

    def test_home_counts_each_kind_and_names_the_changes(self):
        home = self.api.get_planner_home()
        self.assertEqual((home["needs_decision"], home["on_old_bom"], home["due_this_week"]),
                         (1, 1, 1))
        self.assertEqual([(c["row"], c["title"], c["open_work_orders"]) for c in home["changes"]],
                         [("L1", "Thicker plate", 1), ("L2", "Thicker plate", 0)])
        self.assertEqual(home["changes"][0]["uom"], "Nos")

    def test_home_draws_a_limited_number_of_lines_and_counts_all(self):
        self.api.LINES_SHOWN = 2
        tables = self.frappe.tables
        tables["PLM ECO"].insert(0, {"name": "E0", "title": "Decided", "state": "Approved"})
        tables["PLM ECO Item"].insert(0, dict(
            tables["PLM ECO Item"][0], name="L0", parent="E0", disposition_of_stock="Scrap"))
        tables["PLM ECO Item"].append(dict(tables["PLM ECO Item"][1], name="L3", parent="E2"))
        home = self.api.get_planner_home()
        # The decided change was changed last, and still does not push out an undecided one.
        self.assertEqual([c["row"] for c in home["changes"]], ["L1", "L2"])
        self.assertEqual((home["changes_total"], home["needs_decision"]), (4, 2))

    def test_impact_lists_stock_and_work_orders_with_quantities(self):
        impact = self.api.get_impact("E1")
        first = impact["items"][0]
        self.assertEqual((impact["title"], first["item_code"], first["revision"], first["uom"]),
                         ("Thicker plate", "P", "A", "Nos"))
        self.assertEqual(first["stock"], [{"warehouse": "Stores", "qty": 340}])
        self.assertEqual([(w["name"], w["qty"], w["produced_qty"], w["status"])
                          for w in first["work_orders"]], [("WO-1", 40, 10, "In Process")])

    def test_impact_of_a_closed_or_unknown_change_is_refused(self):
        for eco in ("E3", "nope"):
            with self.assertRaises(self.frappe.ValidationError):
                self.api.get_impact(eco)

    def test_lists_work_orders_on_a_replaced_bom(self):
        orders = self.api.get_old_bom_work_orders()
        self.assertEqual([(r["work_order"], r["plm_bom"]) for r in orders["rows"]], [("WO-1", "PB")])
        self.assertEqual(orders["rows"][0]["planned"], "25 Jan 2001 to 3 Feb 2001")

    def test_a_work_order_has_what_the_gantt_and_calendar_draw(self):
        orders = self.frappe.tables["Work Order"]
        orders.append(dict(orders[0], name="WO-3", status="Not Started", planned_end_date=None))
        orders.append(dict(orders[0], name="WO-4", planned_start_date=None, planned_end_date=None))
        rows = {r["name"]: r for r in self.api.get_old_bom_work_orders()["rows"]}
        self.assertEqual({n: (r["title"], r["starts_on"], r["lands_on"], r["theme"])
                          for n, r in rows.items()}, {
            "WO-1": ("WO-1 · 40 Nos", "2001-01-25", "2001-02-03", "blue"),
            # Not planned to an end: drawn on its first day, not up to today.
            "WO-3": ("WO-3 · 40 Nos", "2001-01-25", "2001-01-25", "gray"),
            "WO-4": ("WO-4 · 40 Nos", None, None, "blue")})
        self.assertEqual((rows["WO-3"]["planned"], rows["WO-4"]["planned"]), ("25 Jan 2001", ""))

    def test_a_one_day_work_order_shows_its_date_once_and_a_large_quantity_in_full(self):
        order = self.frappe.tables["Work Order"][0]
        order.update(planned_end_date="2001-01-25 17:00:00", qty=1500000)
        row, = self.api.get_old_bom_work_orders()["rows"]
        self.assertEqual((row["planned"], row["title"]), ("25 Jan 2001", "WO-1 · 1500000 Nos"))

    def test_work_orders_stay_hidden_without_permission_to_read_them(self):
        self.frappe.denied.add(("Work Order", "read"))
        self.assertEqual(self.api.get_old_bom_work_orders(),
                         {"can_read_work_orders": False, "rows": []})
        impact = self.api.get_impact("E1")
        self.assertFalse(impact["can_read_work_orders"])
        self.assertEqual(impact["items"][0]["work_orders"], [])
        self.assertIsNone(self.api.get_planner_home()["on_old_bom"])

    def test_only_planners_managers_and_admins(self):
        self.frappe.roles = ["PLM Viewer"]
        for call in (self.api.get_planner_home, self.api.get_old_bom_work_orders,
                     lambda: self.api.get_impact("E1")):
            with self.assertRaises(self.frappe.PermissionError):
                call()
