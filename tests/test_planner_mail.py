# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""Planners are told when a released change leaves open Work Orders on an old BOM."""
import unittest

from tests.fake_frappe import FrappeTest, Row


class TestPlannerMail(FrappeTest):
    def setUp(self):
        super().setUp()
        self.mail = []
        self.frappe.sendmail = lambda **kwargs: self.mail.append(kwargs)
        self.frappe.utils.get_url_to_report = lambda name: "https://site/" + name
        self.old = {"name": "BOM-A", "state": "Obsolete"}
        self.frappe.tables.update({
            "PLM BOM": [self.old],
            "BOM": [{"name": "ERP-A", "plm_bom": "BOM-A"}],
            "Work Order": [{"name": "WO-2", "bom_no": "ERP-A", "status": "In Process"},
                           {"name": "WO-1", "bom_no": "ERP-A", "status": "Draft"},
                           {"name": "WO-done", "bom_no": "ERP-A", "status": "Completed"},
                           {"name": "WO-other", "bom_no": "ERP-X", "status": "Draft"}],
            "Has Role": [{"role": "PLM Planner", "parenttype": "User", "parent": "plan@example.com"}],
            "User": [{"name": "plan@example.com", "enabled": 1}]})
        self.tell = self.load("chatnext_plm.notifications").tell_planners

    def eco(self, *rows):
        return Row(name="ECO-1", affected_items=[Row(r) for r in rows])

    def test_planners_get_the_open_work_orders_on_the_replaced_bom(self):
        self.tell(self.eco({"bom_from": "BOM-A", "bom_to": "BOM-B"}))
        (mail,) = self.mail
        self.assertEqual(mail["recipients"], ["plan@example.com"])
        self.assertEqual(mail["subject"], "ECO-1: 2 open Work Orders use a superseded BOM")
        self.assertIn("WO-1, WO-2", mail["message"])
        self.assertNotIn("WO-done", mail["message"])
        self.assertNotIn("WO-other", mail["message"])

    def test_a_plant_bom_of_the_replaced_revision_counts(self):
        self.frappe.tables.update({
            "PLM BOM": [{"name": "BOM-A", "state": "Released", "item_revision": "P-A"}],
            "PLM Item Revision": [{"name": "P-A", "part_number": "P", "state": "Obsolete"},
                                  {"name": "P-B", "part_number": "P", "state": "Released"}]})
        self.tell(self.eco({"item_revision_from": "P-A", "item_revision_to": "P-B"}))
        (mail,) = self.mail
        self.assertIn("WO-1, WO-2", mail["message"])

    def plan(self, **line):
        self.frappe.tables.update({
            "Production Plan": [{"name": "PP-1", "status": "Submitted"}],
            "Production Plan Sub Assembly Item": [dict({
                "parent": "PP-1", "parenttype": "Production Plan", "production_item": "P", "bom_no": "ERP-A",
                "qty": 5, "type_of_manufacturing": "In House"}, **line)]})

    def test_planners_get_the_production_plans_too(self):
        self.plan()
        self.tell(self.eco({"bom_from": "BOM-A", "bom_to": "BOM-B"}))
        self.frappe.tables["Work Order"] = []
        self.tell(self.eco({"bom_from": "BOM-A", "bom_to": "BOM-B"}))
        both, plans = self.mail
        self.assertEqual(both["subject"],
                         "ECO-1: 2 open Work Orders and 1 open Production Plans use a superseded BOM")
        self.assertEqual(plans["subject"], "ECO-1: 1 open Production Plans use a superseded BOM")
        for mail, orders in ((both, True), (plans, False)):
            self.assertIn("PP-1", mail["message"])
            self.assertIn("PLM Superseded BOM Production Plans", mail["message"])
            self.assertEqual("PLM Superseded BOM Work Orders" in mail["message"], orders)

    def test_a_plan_with_nothing_left_to_order_is_not_named(self):
        for line in ({"ordered_qty": 5}, {"bom_no": "ERP-X"}):
            self.plan(**line)
            self.tell(self.eco({"bom_from": "BOM-A", "bom_to": "BOM-B"}))
            self.assertNotIn("PP-1", self.mail[-1]["message"])

    def test_silent_when_no_open_work_order_is_hit(self):
        self.tell(self.eco({"bom_from": None, "bom_to": "BOM-B"}))
        self.old["state"] = "Released"
        self.tell(self.eco({"bom_from": "BOM-A", "bom_to": "BOM-A"}))
        self.assertEqual(self.mail, [])


if __name__ == "__main__":
    unittest.main()
