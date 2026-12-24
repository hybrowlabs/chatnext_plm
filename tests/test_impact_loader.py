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
            "Bin": [{"item_code": "P", "actual_qty": 3}, {"item_code": "C", "actual_qty": 7}],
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
        self.assertEqual(plate, {"item": "P", "title": "Plate", "about": "P · Nos", "stock": "3",
                                 "work": "6 in 1 order", "purchase": "None", "sales": "3 in 1 order"})
        # A closed order is not material on the way; a component's work orders are not read.
        self.assertEqual((component["about"], component["work"], component["purchase"]),
                         ("C · component", "—", "30 in 1 order"))
        self.assertIn("  - C: 30 in 1 order", self.eco.impact_summary)

    def test_a_change_recorded_before_the_table_has_no_rows(self):
        from chatnext_plm.logic.impact import impact_table

        self.assertEqual(impact_table(None), {"rows": [], "extra": ""})
        self.assertEqual(impact_table('{"stock": {"P": 1}}')["rows"], [])
