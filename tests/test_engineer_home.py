# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The design engineer's home: what each draft waits on, and the layout of docs/12."""
import unittest

from chatnext_plm.logic import next_step, studio_pages
from tests.fake_frappe import FrappeTest


def blocks(node):
    yield node
    for child in node.get("children") or []:
        yield from blocks(child)


class TestNextStep(unittest.TestCase):
    def test_the_first_thing_in_the_way_is_named(self):
        cases = [
            (dict(change=("E1", "In Approval"), checked_out="Drawing"), "Approval of E1"),
            (dict(change=("E1", "Submitted")), "Approval of E1"),
            (dict(change=("E1", "Approved")), "Release of E1"),
            (dict(checked_out="Drawing", needs_bom=True), "Check in Drawing"),
            (dict(change=("E1", "Draft"), needs_bom=True), "Add a BOM"),
            (dict(change=("E1", "Draft")), "Send E1 for approval"),
            (dict(), "Raise a change"),
        ]
        for facts, expected in cases:
            self.assertEqual(next_step.waiting_on(**facts), expected, facts)


class TestWorkbench(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.roles = ["PLM Engineer"]

        def draft(name, **more):
            return dict({"name": name, "owner": "me@example.com", "state": "Draft"}, **more)

        self.frappe.tables.update({
            "PLM Item Revision": [draft("held"), draft("bare"), draft("bought", source_type="Buy"),
                                  draft("sent")],
            "PLM Document": [{"name": "D1", "title": "Drawing", "checked_out_by": "me@example.com"}],
            "PLM Document Link": [{"parent": "held", "parenttype": "PLM Item Revision",
                                   "document": "D1"}],
            "PLM BOM": [{"name": "B1", "item_revision": "held", "state": "Draft"}],
            "PLM ECO Item": [{"parent": "E1", "parenttype": "PLM ECO", "item_revision_to": "sent"}],
            "PLM ECO": [{"name": "E1", "title": "t", "state": "In Approval",
                         "requested_by": "me@example.com"}],
            "PLM ECO Approval": []})

    def waiting(self):
        drafts = self.load("api.engineer").get_workbench()["drafts"]
        return {r.name: r.waiting_on for r in drafts}

    def test_each_draft_says_what_it_waits_on(self):
        self.assertEqual(self.waiting(), {
            "held": "Check in Drawing", "bare": "Add a BOM", "bought": "Raise a change",
            "sent": "Approval of E1"})

    def test_a_missing_bom_is_not_claimed_without_bom_access(self):
        self.frappe.denied.add(("PLM BOM", "read"))
        self.assertEqual(self.waiting()["bare"], "Raise a change")


class TestPage(unittest.TestCase):
    def setUp(self):
        record = studio_pages._page_record(
            next(p for p in studio_pages.persona.PERSONAS if p.key == "engineer"))
        self.blocks = list(blocks(record["blocks"][0]))
        self.texts = [b.get("componentProps", {}).get("text") for b in self.blocks]
        self.labels = [b.get("componentProps", {}).get("label") for b in self.blocks]

    def test_has_the_headings_and_columns_of_the_mock_up(self):
        for wanted in ("My work", "Continue", "Part", "Rev", "State", "Waiting on",
                       "Sent back to you", "Draft revisions", "Checked out by you",
                       "Change orders open"):
            self.assertIn(wanted, self.texts)

    def test_new_part_is_the_one_solid_button(self):
        solid = [b["componentProps"]["label"] for b in self.blocks
                 if b.get("componentProps", {}).get("variant") == "solid"]
        self.assertEqual(solid, ["New part"])


if __name__ == "__main__":
    unittest.main()
