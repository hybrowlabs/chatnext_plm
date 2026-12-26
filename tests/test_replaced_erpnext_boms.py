# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Which older ERPNext BOMs make way for the new one, and what happens when ERPNext refuses."""
from tests.fake_frappe import FrappeTest, Row


class TestReplacedErpnextBoms(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.tables = {
            "PLM BOM": [{"name": "P-A", "bom_type": "Manufacturing"}, {"name": "P-B", "bom_type": "Manufacturing"},
                        {"name": "P-SALES", "bom_type": "Sales"}],
            "BOM": [self.erp("ERP-OLD", "P-A", is_default=0), self.erp("ERP-NEW", "P-B")],
            "BOM Item": [self.line("ERP-OLD"), self.line("ERP-OLD", parent="OTHER-TOP"), self.line("ERP-NEW")],
        }
        self.steps, self.refused = [], set()
        self.frappe.db.savepoint = lambda name: self.steps.append(("savepoint", name))
        self.frappe.db.rollback = lambda save_point: self.steps.append(("rollback", save_point))
        self.frappe.utils.strip_html = lambda text: text
        self.frappe.get_doc = self.update_log
        self.boms = self.load("integration.parent_boms")

    @staticmethod
    def erp(name, plm_bom, **values):
        return {"name": name, "item": "P", "plm_bom": plm_bom, "docstatus": 1, "is_default": 1, **values}

    @staticmethod
    def line(bom_no, **values):
        return {"parent": "TOP", "parenttype": "BOM", "docstatus": 1, "bom_no": bom_no, **values}

    def update_log(self, values):
        def submit():
            if values["current_bom"] in self.refused:
                raise self.frappe.ValidationError("a loop")
            self.steps.append((values["update_type"], values["current_bom"], values["new_bom"]))
        return Row(insert=lambda **kwargs: None, submit=submit)

    def test_an_older_bom_of_the_same_type_is_named_once(self):
        self.assertEqual(self.boms.replaced_in_use("ERP-NEW"), ["ERP-OLD"])

    def test_boms_that_are_not_replaced_are_left_out(self):
        self.frappe.tables["BOM"] += [
            self.erp("ERP-SALES", "P-SALES"), self.erp("ERP-HAND", None), self.erp("ERP-Q", "P-A", item="Q"),
            self.erp("ERP-DRAFT", "P-A", docstatus=0), self.erp("ERP-CANCELLED", "P-A", docstatus=2)]
        self.frappe.tables["BOM Item"] += [
            self.line(name) for name in ("ERP-SALES", "ERP-HAND", "ERP-Q", "ERP-DRAFT", "ERP-CANCELLED")]
        self.assertEqual(self.boms.replaced_in_use("ERP-NEW"), ["ERP-OLD"])

    def test_only_lines_of_submitted_boms_count(self):
        self.frappe.tables["BOM Item"] = [self.line("ERP-OLD", docstatus=0), self.line("ERP-OLD", docstatus=2)]
        self.assertEqual(self.boms.replaced_in_use("ERP-NEW"), [])

    def test_a_bom_that_is_gone_or_not_the_default_replaces_nothing(self):
        self.assertEqual(self.boms.replaced_in_use("ERP-GONE"), [])
        self.frappe.tables["BOM"][1]["is_default"] = 0
        self.assertEqual(self.boms.replaced_in_use("ERP-NEW"), [])

    def test_the_first_bom_of_an_item_replaces_nothing(self):
        del self.frappe.tables["BOM"][0]
        self.assertEqual(self.boms.replace("ERP-NEW"), [])
        self.assertEqual(self.steps, [])

    def test_a_refusal_undoes_that_bom_only_and_is_returned(self):
        self.frappe.tables["BOM"].append(self.erp("ERP-OLDER", "P-A", is_default=0))
        self.frappe.tables["BOM Item"].append(self.line("ERP-OLDER"))
        self.refused = {"ERP-OLD"}
        errors = self.boms.replace("ERP-NEW")
        self.assertEqual(errors, ["Other BOMs still use the replaced BOM ERP-OLD: a loop"])
        point = self.boms.SAVEPOINT
        self.assertEqual(self.steps, [("savepoint", point), ("rollback", point), ("savepoint", point),
                                      ("Replace BOM", "ERP-OLDER", "ERP-NEW")])
