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
        self.notifications = self.load("chatnext_plm.notifications")
        self.tell = self.notifications.tell_planners

    def eco(self, *rows):
        return Row(doctype="PLM ECO", name="ECO-1", affected_items=[Row(r) for r in rows])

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

    def replaced(self, before="In Review"):
        """P-B replaces P-A, saved from the form of the part."""
        self.frappe.tables.update({
            "PLM BOM": [{"name": "BOM-A", "state": "Released", "item_revision": "P-A"}],
            "PLM Item Revision": [{"name": "P-A", "part_number": "P", "state": "Obsolete"},
                                  {"name": "P-B", "part_number": "P", "revision": "B", "state": "Released"}]})
        self.notifications.on_revision_update(Row(
            doctype="PLM Item Revision", name="P-B", part_number="P", state="Released", previous_revision="P-A",
            get_doc_before_save=lambda: before and Row(state=before)))

    def test_a_release_from_the_form_of_the_part_tells_them_too(self):
        self.replaced()
        (mail,) = self.mail
        self.assertEqual((mail["recipients"], mail["subject"]),
                         (["plan@example.com"], "P-B: 2 open Work Orders use a superseded BOM"))
        self.assertEqual((mail["reference_doctype"], mail["reference_name"]), ("PLM Item Revision", "P-B"))
        self.assertIn("WO-1, WO-2", mail["message"])

    def test_a_later_save_or_an_imported_part_does_not(self):
        self.replaced(before="Released")
        self.replaced(before=None)
        self.assertEqual(self.mail, [])

    def test_a_bom_made_obsolete_on_its_form_tells_them_once(self):
        for before in ("Released", "Obsolete"):
            self.notifications.on_bom_update(Row(self.old, doctype="PLM BOM",
                                                 get_doc_before_save=lambda state=before: Row(state=state)))
        (mail,) = self.mail
        self.assertEqual(mail["subject"], "BOM-A: 2 open Work Orders use a superseded BOM")

    def retire(self, before="Released"):
        """P is made obsolete on its form, and no revision replaces it."""
        self.frappe.tables.update({
            "PLM BOM": [{"name": "BOM-A", "state": "Released", "item_revision": "P-A"}],
            "PLM Item Revision": [{"name": "P-A", "part_number": "P", "state": "Obsolete"}]})
        self.notifications.on_revision_update(Row(
            doctype="PLM Item Revision", name="P-A", part_number="P", state="Obsolete",
            get_doc_before_save=lambda: Row(state=before)))

    def test_a_part_made_obsolete_tells_them_which_orders_still_make_it(self):
        self.plan()
        self.retire()
        (mail,) = self.mail
        self.assertEqual((mail["recipients"], mail["subject"]), (
            ["plan@example.com"], "P-A: 2 open Work Orders and 1 open Production Plans make an obsolete part"))
        self.assertIn("WO-1, WO-2<br>PP-1", mail["message"])
        self.assertNotIn("Superseded", mail["message"])

    def test_a_later_save_of_it_or_one_without_open_orders_does_not(self):
        self.retire(before="Obsolete")
        self.frappe.tables["BOM"] = []
        self.retire()
        self.assertEqual(self.mail, [])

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
