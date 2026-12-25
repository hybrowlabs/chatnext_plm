# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""A part moves through its lifecycle from the part page, without the desk."""
import sys
import types
import unittest

from tests.fake_frappe import FrappeTest, Row
from tests.test_change_screens import blocks, page_of, scripts


class TestPartPage(unittest.TestCase):
    def setUp(self):
        self.page = page_of("plm-part")
        self.scripts = " ".join(scripts(self.page))

    def test_offers_the_workflow_actions_and_asks_before_the_final_ones(self):
        apply = next(s for s in scripts(self.page) if "engineer.apply_part_action" in s)
        self.assertIn("action: dataItem.action", apply)
        self.assertIn("dialog.confirm(", apply)
        # The note about a BOM left behind depends on the part's state.
        self.assertEqual(apply.count("part.reload()).then(() => bom.reload())"), 2)

    def test_says_why_an_own_part_has_no_release(self):
        (note,) = [b for b in blocks(self.page) if b["componentName"] == "Alert"
                   and b["componentProps"]["title"] == "You created this part"]
        self.assertEqual(note["componentProps"]["description"],
                         "Another PLM Manager has to release it.")
        self.assertEqual(note["visibilityCondition"], "part.data?.own_release")

    def test_starts_a_new_revision_and_opens_it(self):
        button = next(b for b in blocks(self.page)
                      if b.get("componentProps", {}).get("label") == "New revision")
        self.assertEqual(button["visibilityCondition"], "part.data?.can_revise")
        script = button["componentEvents"]["click"]["script"]
        self.assertIn("plm_item_revision.new_revision", script)
        self.assertIn("/plm/part/", script)

    def test_an_empty_bom_can_start_from_the_previous_one(self):
        editor = " ".join(scripts(page_of("plm-bom-editor")))
        self.assertIn("plm_bom.copy_previous", editor)
        button = next(b for b in blocks(page_of("plm-bom-editor"))
                      if b.get("blockName") == "copy-bom")
        self.assertIn("part.data?.can_raise_change", button["visibilityCondition"])

    def test_both_pages_say_that_the_bom_was_left_behind(self):
        for name in ("plm-part", "plm-bom-editor"):
            (note,) = [b for b in blocks(page_of(name)) if b["componentName"] == "Alert"
                       and b["componentProps"]["title"].startswith("The BOM is still")]
            self.assertEqual(note["visibilityCondition"], "bom.data?.left_behind && part.data?.part")
            buttons = {b["componentProps"]["label"]: b for b in note["componentSlots"]["actions"]["slotContent"]}
            self.assertEqual(list(buttons), ["Submit BOM for review", "Release BOM", "Return BOM to Draft"])
            release = buttons["Release BOM"]
            self.assertIn("dialog.confirm(", release["componentEvents"]["click"]["script"])
            self.assertEqual(release["visibilityCondition"], "bom.data?.actions?.includes('Release')")


class TestApi(FrappeTest):
    def setUp(self):
        super().setUp()
        self.applied = []
        self.part = Row(name="P-A", part_number="P", state="Draft", description="")
        self.part.check_permission = lambda ptype: None
        self.frappe.get_doc = lambda doctype, name: self.part
        workflow = types.ModuleType("frappe.model.workflow")
        workflow.apply_workflow = lambda doc, action: self.applied.append((doc.name, action))
        workflow.get_transitions = lambda doc: [Row(action="Submit for Review")]
        # As in Frappe, which only asks this when the action is taken.
        workflow.has_approval_access = lambda user, doc, transition: (
            user == "Administrator" or transition.get("allow_self_approval") or user != doc.get("owner"))
        self.workflow = workflow
        sys.modules.update({"frappe.model": types.ModuleType("frappe.model"),
                            "frappe.model.workflow": workflow})
        self.api = self.load("api.engineer")
        self.frappe.roles = ["PLM Engineer"]

    def test_applies_through_the_workflow(self):
        self.api.apply_part_action("P-A", "Submit for Review")
        self.assertEqual(self.applied, [("P-A", "Submit for Review")])

    def test_offers_what_the_workflow_allows(self):
        self.assertEqual(self.api._part_actions(self.part), ["Submit for Review"])
        self.frappe.roles = ["PLM Viewer"]
        self.assertEqual(self.api._part_actions(self.part), [])

    def test_a_creator_is_not_offered_the_release_of_their_own_part(self):
        self.frappe.roles = ["PLM Manager"]
        self.workflow.get_transitions = lambda doc: [
            Row(action="Return to Draft", allow_self_approval=1), Row(action="Release", allow_self_approval=0)]
        for owner, expected in ((self.frappe.session.user, ["Return to Draft"]),
                                ("eng@example.com", ["Return to Draft", "Release"])):
            with self.subTest(owner=owner):
                self.part.owner = owner
                self.assertEqual(self.api._part_actions(self.part), expected)
                self.assertEqual(self.api._own_release(self.part), "Release" not in expected)

    def test_the_note_on_an_own_part_leaves_out_other_roles_and_parts_on_a_change(self):
        self.part.owner = self.frappe.session.user
        self.assertFalse(self.api._own_release(self.part))  # nothing to release
        self.workflow.get_transitions = lambda doc: [Row(action="Release", allow_self_approval=0)]
        self.assertTrue(self.api._own_release(self.part))
        self.frappe.tables.update({
            "PLM ECO Item": [{"parent": "ECO-1", "item_revision_to": "P-A", "parenttype": "PLM ECO"}],
            "PLM ECO": [{"name": "ECO-1", "state": "In Approval"}]})
        self.assertFalse(self.api._own_release(self.part))  # the change releases it
        self.frappe.tables["PLM ECO Item"] = []
        self.frappe.roles = ["PLM Viewer"]
        self.assertFalse(self.api._own_release(self.part))

    def test_a_viewer_and_a_filter_are_refused(self):
        with self.assertRaises(Exception):
            self.api.apply_part_action({"state": "Draft"}, "Cancel")
        self.frappe.roles = ["PLM Viewer"]
        with self.assertRaises(self.frappe.PermissionError):
            self.api.apply_part_action("P-A", "Cancel")
        self.assertEqual(self.applied, [])

    def test_a_new_revision_only_after_a_release_with_none_in_work(self):
        for states, expected in ((["Released"], True), (["Released", "Draft"], False),
                                 (["Draft"], False)):
            self.part.state = states[0]
            history = [{"state": state} for state in states]
            self.assertEqual(self.api._can_revise(self.part, history), expected, states)


if __name__ == "__main__":
    unittest.main()
