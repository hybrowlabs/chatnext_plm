# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Document differences and past decisions for the reviewer screens."""
import unittest

from tests.fake_frappe import FrappeTest, Row


class TestReviewerApi(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.roles = ["PLM Approver"]

        def link(parent, document, usage="Reference"):
            return {"parent": parent, "parenttype": "PLM Item Revision", "document": document, "usage": usage}

        self.items = [Row(item_revision_from="P-A", item_revision_to="P-B", bom_from=None, bom_to=None)]
        self.items[0].as_dict = lambda: dict(self.items[0])
        self.frappe.tables.update({
            "PLM ECO": [{"name": "E1", "title": "Thicker", "state": "In Approval", "affected_items": self.items}],
            "PLM Document Link": [link("P-A", "D1"), link("P-A", "D2"), link("P-B", "D2", "Primary"),
                                  link("P-B", "D3")],
            "PLM Document": [{"name": n, "title": n + " title", "version": 1} for n in ("D1", "D2", "D3")],
            "PLM ECO Approval": []})
        self.api = self.load("api.approver")

    def approval(self, parent, user, decision, decided_on=None):
        return {"parent": parent, "parenttype": "PLM ECO", "user": user, "decision": decision,
                "approver_role": "PLM Approver", "comment": "c", "decided_on": decided_on}

    def test_review_shows_which_documents_the_new_revision_changes(self):
        documents = self.api.get_eco_review("E1")["items"][0]["documents"]
        self.assertEqual([(d["name"], d["change"], d["title"]) for d in documents],
                         [("D3", "added", "D3 title"), ("D1", "removed", "D1 title"),
                          ("D2", "usage changed", "D2 title")])

    def test_sample_data_is_marked(self):
        self.assertFalse(self.api.get_eco_review("E1")["eco"]["is_sample"])
        self.frappe.tables["PLM ECO"][0]["is_sample"] = 1
        self.assertTrue(self.api.get_eco_review("E1")["eco"]["is_sample"])

    def test_documents_the_reviewer_may_not_list_are_left_out(self):
        listed = self.frappe.get_list
        self.frappe.get_list = lambda doctype, **kw: (
            [] if doctype == "PLM Document" else listed(doctype, **kw))
        self.assertEqual(self.api.get_eco_review("E1")["items"][0]["documents"], [])

    def test_a_revision_the_reviewer_may_not_read_is_not_compared(self):
        self.frappe.has_permission = lambda doctype, ptype="read", doc=None, throw=False: doc != "P-A"
        self.assertEqual(self.api.get_eco_review("E1")["items"][0]["documents"], [])

    def test_review_names_the_changed_fields_of_the_part(self):
        self.frappe.tables["PLM Item Revision"] = [
            {"name": "P-A", "material_spec": "Steel", "mass_kg": 1.5, "state": "Released"},
            {"name": "P-B", "material_spec": "Aluminium", "mass_kg": 0.6, "state": "In Review"}]

        def fields():
            return self.api.get_eco_review("E1")["items"][0]["fields"]
        self.assertEqual(fields(), "Changed Mass (kg): 1.5 → 0.6\nChanged Material Specification: Steel → Aluminium")
        self.items[0]["item_revision_from"] = None  # a new part has nothing to compare with
        self.assertEqual(fields(), "")
        self.items[0]["item_revision_from"] = "P-A"
        self.hide("PLM Item Revision", "P-A")
        self.assertEqual(fields(), "")

    def test_the_models_are_those_of_the_new_revision(self):
        self.assertEqual([(d["name"], d["title"]) for d in self.api.get_eco_review("E1")["documents"]],
                         [("D2", "P-B · D2 title"), ("D3", "P-B · D3 title")])

    def test_the_models_of_an_unreadable_revision_or_document_are_left_out(self):
        self.frappe.has_permission = lambda doctype, ptype="read", doc=None, throw=False: doc != "P-B"
        self.assertEqual(self.api.get_eco_review("E1")["documents"], [])
        self.frappe.has_permission = lambda *a, **k: True
        listed = self.frappe.get_list
        self.frappe.get_list = lambda doctype, **kw: (
            [] if doctype == "PLM Document" else listed(doctype, **kw))
        self.assertEqual(self.api.get_eco_review("E1")["documents"], [])

    def test_bom_rows_compare_the_two_boms_with_component_names(self):
        def lines(name, *wanted):
            return [Row(parent=name, parenttype="PLM BOM", component=c, component_type="Item",
                        qty=q, uom="Nos", idx=i) for i, (c, q) in enumerate(wanted, 1)]

        old, new = lines("B1", ("SCREW", 4), ("GASKET", 1)), lines("B2", ("SCREW", 6), ("WASHER", 2))
        self.frappe.tables.update({
            "PLM BOM": [{"name": "B1", "quantity": 1, "lines": old},
                        {"name": "B2", "quantity": 1, "lines": new}],
            "PLM BOM Line": old + new, "Item": [{"name": "SCREW", "item_name": "M4 screw"}]})
        self.items[0].update(bom_from="B1", bom_to="B2")
        rows = self.api.get_eco_review("E1")["bom_rows"]
        self.assertEqual({(r["component"], r["title"], r["status"], r["bom"]) for r in rows},
                         {("SCREW", "M4 screw", "Changed", ""), ("GASKET", None, "Removed", ""),
                          ("WASHER", None, "Added", "")})

    def test_a_bom_the_reviewer_may_not_read_gives_no_rows(self):
        self.items[0].update(bom_from="B1", bom_to="B2")
        self.frappe.has_permission = lambda doctype, ptype="read", doc=None, throw=False: doc != "B1"
        self.assertEqual(self.api.get_eco_review("E1")["bom_rows"], [])

    def test_review_gives_the_facts_in_readable_form(self):
        self.frappe.tables["User"] = [{"name": "asha@example.com", "full_name": "Asha Rao"}]
        self.frappe.tables["PLM ECO"][0].update(effective_date="2099-01-04",
                                                requested_by="asha@example.com")
        eco = self.api.get_eco_review("E1")["eco"]
        self.assertEqual((eco["effective"], eco["raised_by"]), ("4 Jan 2099", "Asha Rao"))

    def test_review_lists_the_approvals(self):
        self.frappe.tables["PLM ECO Approval"] = [self.approval("E1", "ann@example.com", "Approved")]
        self.frappe.tables["User"] = [{"name": "ann@example.com", "full_name": "Ann Lee"}]
        self.assertEqual([(a["user"], a["user_name"]) for a in self.api.get_eco_review("E1")["approvals"]],
                         [("ann@example.com", "Ann Lee")])

    def test_i_may_decide_only_while_my_approval_is_pending(self):
        def can_decide(rows, state="In Approval", requested_by=None):
            self.frappe.tables["PLM ECO"][0].update(state=state, requested_by=requested_by)
            self.frappe.tables["PLM ECO Approval"] = rows
            return self.api.get_eco_review("E1")["can_decide"]

        mine = self.approval("E1", "me@example.com", "Pending")
        self.assertTrue(can_decide([mine]))
        self.assertFalse(can_decide([self.approval("E1", "me@example.com", "Approved")]))
        self.assertFalse(can_decide([self.approval("E1", "other@example.com", "Pending")]))
        self.assertFalse(can_decide([mine], state="Approved"))
        self.assertFalse(can_decide([mine], requested_by="me@example.com"))

    def test_review_and_queue_state_the_terms_i_sign_off(self):
        self.frappe.tables["PLM ECO"][0].update(
            change_class="Major", effectivity_mode="Serial", serial_from="SN100", serial_to="SN200",
            source_ecr="ECR-7", submitted_on="2026-01-01 00:00:00")
        self.frappe.tables["PLM ECO Approval"] = [self.approval("E1", "me@example.com", "Pending")]
        terms = "Major change\nEffective for serial SN100 to SN200\nAnswers ECR-7"
        self.assertEqual(self.api.get_eco_review("E1")["eco"]["terms"], terms)
        self.assertEqual([e["terms"] for e in self.api.get_queue()], [terms])

    def test_the_queue_names_what_changes_on_the_part_itself(self):
        self.frappe.tables.update({
            "PLM ECO Item": [dict(self.items[0], parent="E1", parenttype="PLM ECO")],
            "PLM Item Revision": [{"name": "P-A", "material_spec": "Steel", "state": "Released"},
                                  {"name": "P-B", "material_spec": "Aluminium", "state": "In Review"}],
            "PLM ECO Approval": [self.approval("E1", "me@example.com", "Pending")]})
        self.frappe.tables["PLM ECO"][0]["submitted_on"] = "2026-01-01 00:00:00"
        self.assertEqual(self.api.get_queue()[0]["changes"],
                         "P-A → P-B\nChanged Material Specification: Steel → Aluminium")
        for hidden in ("P-A", "P-B"):
            self.hide("PLM Item Revision", hidden)
            with self.subTest(hidden=hidden):
                self.assertEqual(self.api.get_queue()[0]["changes"], "P-A → P-B")

    def test_past_decisions_are_my_own_newest_first(self):
        self.frappe.tables["PLM ECO"].append({"name": "E2", "title": "Older", "state": "Released"})
        self.frappe.tables["PLM ECO Approval"] = [
            self.approval("E2", "me@example.com", "Approved", "2026-01-01"),
            self.approval("E1", "me@example.com", "Rejected", "2026-01-09"),
            self.approval("E1", "other@example.com", "Approved", "2026-01-10"),
            self.approval("E1", "me@example.com", "Pending")]
        self.assertEqual([(d["eco"], d["title"], d["decision"]) for d in self.api.get_decisions()],
                         [("E1", "Thicker", "Rejected"), ("E2", "Older", "Approved")])
        # worded like the other lists, not as a stored time
        self.assertRegex(self.api.get_decisions()[0]["decided"], r"^9 Jan( \d{4})?$")

    def test_other_roles_are_refused(self):
        self.frappe.roles = ["PLM Viewer"]
        with self.assertRaises(self.frappe.PermissionError):
            self.api.get_decisions()


if __name__ == "__main__":
    unittest.main()
