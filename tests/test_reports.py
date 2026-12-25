# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""The Script Reports, run against tests/fake_frappe.py."""

import unittest

from tests.fake_frappe import NOW, FrappeTest


class TestReports(FrappeTest):
    def report(self, name):
        return self.load("chatnext_plm.report.%s.%s" % (name, name))

    def _boms(self):
        self.frappe.roles = ["PLM Manager"]
        line = {"parenttype": "PLM BOM", "component_type": "PLM Item Revision"}
        self.frappe.tables.update({
            "PLM BOM": [{"name": "B1", "item_revision": "TOP", "state": "Released"},
                        {"name": "B2", "item_revision": "SUB", "state": "Released"}],
            "PLM BOM Line": [dict(line, parent="B1", component="SUB", qty=1),
                             dict(line, parent="B2", component="PART", qty=2)]})

    def test_where_used_walks_up_the_levels(self):
        self._boms()
        _, data, _ = self.report("plm_where_used").execute({"component": "PART", "multi_level": 1})
        self.assertEqual([(r["parent"], r["level"]) for r in data], [("SUB", 1), ("TOP", 2)])
        with self.assertRaises(self.frappe.ValidationError):
            self.report("plm_where_used").execute({})

    def test_where_used_says_when_it_leaves_rows_out(self):
        self._boms()
        report = self.report("plm_where_used")
        report.MAX_ROWS = 1
        _, data, message = report.execute({"component": "PART", "multi_level": 1})
        self.assertEqual([r["parent"] for r in data], ["SUB"])
        self.assertIn("1", message)
        report.MAX_ROWS = 2
        _, data, message = report.execute({"component": "PART", "multi_level": 1})
        self.assertEqual((len(data), message), (2, None))

    def test_where_used_takes_an_erpnext_item(self):
        self._boms()
        self.frappe.tables["PLM BOM Line"].append(
            {"parent": "B2", "parenttype": "PLM BOM", "component": "SCREW", "component_type": "Item", "qty": 4})
        _, data, _ = self.report("plm_where_used").execute({"item": "SCREW", "multi_level": 1})
        self.assertEqual([(r["parent"], r["level"]) for r in data], [("SUB", 1), ("TOP", 2)])
        # PART is a revision on those lines, not an ERPNext Item.
        _, data, _ = self.report("plm_where_used").execute({"item": "PART", "multi_level": 1})
        self.assertEqual(data, [])

    def test_bom_compare_reports_changes_and_checks_access(self):
        self._boms()
        report = self.report("plm_bom_compare")
        _, rows = report.execute({"bom_a": "B1", "bom_b": "B2"})
        self.assertEqual({(r["component"], r["change"]) for r in rows},
                         {("PART", "Added"), ("SUB", "Removed")})
        self.frappe.denied.add(("PLM BOM", "read"))
        with self.assertRaises(self.frappe.PermissionError):
            report.compare_boms("B1", "B2")

    def test_open_ecos(self):
        self.frappe.tables["PLM ECO"] = [
            {"name": "E1", "state": "Draft", "modified": NOW},
            {"name": "E2", "state": "Released", "modified": NOW}]
        _, data = self.report("plm_open_ecos").execute()
        self.assertEqual([r["eco"] for r in data], ["E1"])

    def test_eco_history_filters_by_state(self):
        self.frappe.tables["PLM ECO"] = [{"name": "E1", "state": "Released"},
                                         {"name": "E2", "state": "Draft"}]
        _, data = self.report("plm_eco_history").execute({"state": "Released"})
        self.assertEqual([r["eco"] for r in data], ["E1"])

    def test_eco_history_applies_a_single_date_bound(self):
        seen = []
        self.frappe.get_list = lambda doctype, filters=None, fields=None: seen.append(filters) or []
        report = self.report("plm_eco_history")
        report.execute({"from_date": "2026-03-01"})
        report.execute({"to_date": "2026-03-31"})
        self.assertEqual([f["creation"] for f in seen],
                         [["between", ["2026-03-01", "2999-12-31"]],
                          ["between", ["1900-01-01", "2026-03-31"]]])

    def test_superseded_bom_work_orders(self):
        self.frappe.tables.update({
            "Work Order": [{"name": "W1", "bom_no": "BOM-1", "status": "In Process"},
                           {"name": "W2", "bom_no": "BOM-2", "status": "In Process"}],
            "BOM": [{"name": "BOM-1", "plm_bom": "B1"}, {"name": "BOM-2", "plm_bom": "B2"}],
            "PLM BOM": [{"name": "B1", "state": "Obsolete"}, {"name": "B2", "state": "Released"}]})
        _, data = self.report("plm_superseded_bom_work_orders").execute()
        self.assertEqual([r["work_order"] for r in data], ["W1"])

    def test_superseded_work_orders_include_the_other_boms_of_a_replaced_revision(self):
        self.frappe.tables.update({
            "Work Order": [{"name": "W1", "bom_no": "BOM-1", "status": "In Process"},
                           {"name": "W2", "bom_no": "BOM-2", "status": "In Process"}],
            "BOM": [{"name": "BOM-1", "plm_bom": "PLANT"}, {"name": "BOM-2", "plm_bom": "RETIRED"}],
            # Both stay Released; only P has a newer revision to move to.
            "PLM BOM": [{"name": "PLANT", "state": "Released", "item_revision": "P-A"},
                        {"name": "RETIRED", "state": "Released", "item_revision": "Q-A"}],
            "PLM Item Revision": [{"name": "P-A", "part_number": "P", "state": "Obsolete"},
                                  {"name": "P-B", "part_number": "P", "state": "Released"},
                                  {"name": "Q-A", "part_number": "Q", "state": "Obsolete"}]})
        _, data = self.report("plm_superseded_bom_work_orders").execute()
        self.assertEqual([r["work_order"] for r in data], ["W1"])


if __name__ == "__main__":
    unittest.main()
