# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""ECO impact reads open Work Orders and stock for the affected items."""

import json

from tests.fake_frappe import FrappeTest, Row


class Eco(Row):
    def check_permission(self, ptype):
        self.__dict__.setdefault("checked", []).append(ptype)

    def db_set(self, field, value=None, **kwargs):
        self.update(field if isinstance(field, dict) else {field: value})


class TestImpactLoader(FrappeTest):
    def setUp(self):
        super().setUp()
        row = Row(item_revision_from="P-A", item_revision_to="P-B")
        row.__dict__["as_dict"] = lambda: dict(row)
        self.eco = Eco(name="ECO-1", state="Draft", affected_items=[row])
        self.frappe.tables = {
            "PLM Item Revision": [{"name": "P-A", "erpnext_item": "P"}, {"name": "P-B"}],
            "Work Order": [{"name": "WO-1", "production_item": "P", "status": "Stock Reserved",
                            "docstatus": 1, "qty": 10, "produced_qty": 4}],
            "BOM": [{"name": "BOM-P", "item": "P", "is_default": 1, "docstatus": 1}],
            "BOM Item": [{"parent": "BOM-P", "item_code": "C"}],
            "Bin": [{"item_code": "P", "warehouse": "Stores", "actual_qty": 3}, {"item_code": "C", "actual_qty": 7}],
        }
        select = self.frappe.get_all

        def get_all(doctype, or_filters=None, **kwargs):
            rows = select(doctype, **kwargs)
            if or_filters:
                rows = [r for r in rows if any(r.get(f) in v for f, (_op, v) in or_filters.items())]
            return rows

        self.frappe.get_all = get_all
        self.frappe.get_doc = lambda doctype, name: self.eco
        self.impact = self.load("chatnext_plm.impact")

    def test_summary_is_stored_on_the_eco(self):
        result = self.impact.refresh_impact("ECO-1")
        self.assertEqual(self.eco.__dict__["checked"], ["write"])
        self.assertEqual([w["name"] for w in result["open_work_orders"]], ["WO-1"])
        self.assertEqual(result["stock"], {"P": 3.0, "C": 7.0})
        self.assertIn("6 remaining", self.eco.impact_summary)
        self.assertIn("open_work_orders", json.loads(self.eco.impact_json))

    def test_a_new_part_without_an_erpnext_item_still_counts(self):
        row = Row(item_revision_to="P-B")  # P-B has never been released
        row.__dict__["as_dict"] = lambda: dict(row)
        self.eco.affected_items = [row]
        self.impact.refresh_impact("ECO-1")
        self.assertIn("Affected items: 1", self.eco.impact_summary)

    def test_records_that_the_change_does_not_touch_are_left_out(self):
        alone = self.impact.refresh_impact("ECO-1")
        tables = self.frappe.tables
        order = tables["Work Order"][0]
        tables["Work Order"] += [dict(order, name="WO-DRAFT", docstatus=0), dict(order, name="WO-DONE", status="Completed"),
                                 dict(order, name="WO-OTHER", production_item="X", bom_no="BOM-X")]
        bom = tables["BOM"][0]
        tables["BOM"][:0] = [dict(bom, name="BOM-OLD", is_default=0), dict(bom, name="BOM-DRAFT", docstatus=0),
                             dict(bom, name="BOM-X", item="X")]
        tables["BOM Item"] += [{"parent": name, "item_code": "X"} for name in ("BOM-OLD", "BOM-DRAFT", "BOM-X")]
        tables["Bin"].append({"item_code": "X", "warehouse": "Stores", "actual_qty": 99})
        self.assertEqual(self.impact.refresh_impact("ECO-1"), alone)

    def test_a_work_order_on_a_replaced_bom_counts_whatever_it_makes(self):
        self.frappe.tables["PLM BOM"] = [{"name": "PB-1", "erpnext_bom": "BOM-X"}, {"name": "PB-2"}]
        self.eco.affected_items[0].update(bom_from="PB-1", bom_to="PB-2")
        self.frappe.tables["Work Order"].append(
            {"name": "WO-X", "production_item": "X", "bom_no": "BOM-X", "status": "Not Started", "docstatus": 1, "qty": 1})
        found = self.impact.refresh_impact("ECO-1")["open_work_orders"]
        self.assertEqual(sorted(order["name"] for order in found), ["WO-1", "WO-X"])

    def test_a_recorded_impact_is_fixed_once_the_eco_is_in_approval(self):
        for state in ("Draft", "Submitted"):
            self.eco.update(state=state, impact_summary="earlier")
            self.impact.refresh_impact("ECO-1")
            self.assertNotEqual(self.eco.impact_summary, "earlier", state)
        for state in ("In Approval", "Approved"):
            self.eco.update(state=state, impact_summary="earlier")
            with self.assertRaisesRegex(self.frappe.ValidationError, "recorded when"):
                self.impact.refresh_impact("ECO-1")
            self.assertEqual(self.eco.impact_summary, "earlier", state)
            self.eco.impact_summary = None  # none was recorded at the submission
            self.impact.refresh_impact("ECO-1")
            self.assertTrue(self.eco.impact_summary, state)

    def test_a_closed_eco_keeps_its_summary(self):
        self.eco.state = "Released"
        with self.assertRaises(self.frappe.ValidationError):
            self.impact.refresh_impact("ECO-1")
        self.assertIsNone(self.eco.impact_summary)


class TestImpactTable(TestImpactLoader):
    """#554: a row per item, with what is still on order."""

    def setUp(self):
        super().setUp()
        line = dict(docstatus=1, conversion_factor=1)
        self.frappe.tables.update({
            "Item": [{"name": "P", "item_name": "Plate", "stock_uom": "Nos"}],
            "Purchase Order": [{"name": "PO-1", "status": "To Receive"},
                               {"name": "PO-2", "status": "Closed"}],
            "Purchase Order Item": [
                dict(line, parent="PO-1", item_code="C", qty=5, received_qty=2, conversion_factor=10),
                dict(line, parent="PO-2", item_code="C", qty=9, received_qty=0)],
            "Sales Order": [{"name": "SO-1", "status": "To Deliver and Bill"}],
            "Sales Order Item": [dict(line, parent="SO-1", item_code="P", qty=4, delivered_qty=1)],
        })

    def test_each_item_has_its_stock_and_open_orders(self):
        from chatnext_plm.logic.impact import impact_table

        self.impact.refresh_impact("ECO-1")
        plate, component = impact_table(self.eco.impact_json)["rows"]
        self.assertEqual(plate, {"item": "P", "title": "Plate", "about": "P",
                                 "stock": {"qty": "3 Nos", "note": "Stores"},
                                 "work": {"qty": "6 Nos", "note": "1 open"},
                                 "purchase": {"qty": "", "note": "None"},
                                 "sales": {"qty": "3 Nos", "note": "1 open"}})
        # A closed order is not material on the way; a component's work orders are not read.
        self.assertEqual((component["about"], component["work"], component["purchase"]),
                         ("C · component", {"qty": "", "note": "Not checked"},
                          {"qty": "30", "note": "1 open"}))
        self.assertIn("  - C: 30 in 1 order", self.eco.impact_summary)

    def test_an_order_that_waits_for_its_advance_payment_is_still_open(self):
        def orders():
            rows = self.impact.refresh_impact("ECO-1")["rows"]
            return {r["item"]: (r["purchase"], r["sales"]) for r in rows}

        usual = orders()
        self.assertEqual(usual, {"P": ((0, 0.0), (1, 3.0)), "C": ((1, 30.0), (0, 0.0))})
        for doctype in ("Purchase Order", "Sales Order"):
            self.frappe.tables[doctype][0]["status"] = "To Pay"
        self.assertEqual(orders(), usual)
        # The status stays while the payment is open, also when everything has arrived.
        self.frappe.tables["Purchase Order Item"][0]["received_qty"] = 5
        self.frappe.tables["Sales Order Item"][0]["delivered_qty"] = 4
        self.assertEqual(orders(), dict.fromkeys("PC", ((0, 0.0), (0, 0.0))))

    def test_parts_at_a_subcontractor_are_on_order_once(self):
        def purchase():
            rows = self.impact.refresh_impact("ECO-1")["rows"]
            return next(r["purchase"] for r in rows if r["item"] == "P")

        line = dict(docstatus=1, received_qty=0)
        self.frappe.tables["Purchase Order Item"].append(
            dict(line, name="POL-3", parent="PO-3", item_code="SERVICE", qty=1, fg_item="P", fg_item_qty=100))
        self.frappe.tables["Purchase Order"].append({"name": "PO-3", "status": "To Receive"})
        self.assertEqual(purchase(), (1, 100.0))
        # The Subcontracting Order takes over 60 of the 100, and 20 of those have arrived.
        self.frappe.tables["Subcontracting Order Item"] = [
            dict(line, parent="SCO-1", item_code="P", qty=60, received_qty=20, purchase_order_item="POL-3")]
        order = {"name": "SCO-1", "status": "Partially Received"}
        self.frappe.tables["Subcontracting Order"] = [order]
        self.assertEqual(purchase(), (2, 80.0))
        self.assertIn("subcontracting orders:\n  - C: 30 in 1 order\n  - P: 80 in 2 orders",
                      self.eco.impact_summary)
        order["status"] = "Closed"
        self.assertEqual(purchase(), (1, 40.0))

    def test_draft_order_lines_and_lines_of_other_items_are_not_on_the_way(self):
        alone = self.impact.refresh_impact("ECO-1")
        for doctype in ("Purchase Order Item", "Sales Order Item"):
            line = self.frappe.tables[doctype][0]
            self.frappe.tables[doctype] += [dict(line, docstatus=0), dict(line, item_code="X")]
        self.frappe.tables["Item"].append({"name": "X", "item_name": "Other", "stock_uom": "Kg"})
        self.assertEqual(self.impact.refresh_impact("ECO-1"), alone)

    def test_stock_in_several_warehouses_names_each_with_its_share(self):
        from chatnext_plm.logic.impact import impact_table

        self.frappe.tables["Bin"] = [
            {"item_code": "P", "warehouse": "Line", "actual_qty": 140},
            {"item_code": "P", "warehouse": "Stores", "actual_qty": 200},
            {"item_code": "P", "warehouse": "Scrap", "actual_qty": 0}]
        self.impact.refresh_impact("ECO-1")
        plate, component = impact_table(self.eco.impact_json)["rows"]
        self.assertEqual(plate["stock"], {"qty": "340 Nos", "note": "Stores 200, Line 140"})
        self.assertEqual(component["stock"], {"qty": "", "note": "None"})

    def test_a_change_recorded_without_warehouses_still_shows_its_stock(self):
        from chatnext_plm.logic.impact import impact_table

        self.impact.refresh_impact("ECO-1")
        stored = json.loads(self.eco.impact_json)
        for row in stored["rows"]:
            del row["warehouses"]
        self.assertEqual(impact_table(json.dumps(stored))["rows"][0]["stock"], {"qty": "3 Nos", "note": ""})

    def test_a_change_recorded_before_the_table_has_no_rows(self):
        from chatnext_plm.logic.impact import impact_table

        self.assertEqual(impact_table(None), {"rows": [], "extra": ""})
        self.assertEqual(impact_table('{"stock": {"P": 1}}')["rows"], [])
