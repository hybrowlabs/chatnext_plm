# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The guided first change says which step is next, who does it and on which page (#793)."""
import unittest

from chatnext_plm.logic import first_change as guide
from tests.test_navigation import pages
from tests.test_studio_app import blocks

A = {"name": "SAMPLE-0002-A", "part_number": "SAMPLE-0002", "state": "Released", "sync_status": "Synced",
     "erpnext_item": "SAMPLE-0002"}
B = {"name": "SAMPLE-0002-B", "part_number": "SAMPLE-0002", "state": "Draft",
     "previous_revision": "SAMPLE-0002-A", "sync_status": "Not Synced"}
RELEASED = dict(B, state="Released")
PEOPLE = {"PLM Engineer": ["Ann"], "PLM Approver": ["Bo"], "PLM Manager": ["Cy"]}
ALL = tuple(PEOPLE)


def change(state):
    return {"name": "ECO/1", "state": state}


def ask(revision, eco=None, people=PEOPLE, held=ALL, decides=True, sees_item=True):
    return guide.guide(revision, eco, ["PLM Approver"], people, held, decides, sees_item)


def current(result):
    return [step for step in result["steps"] if step["status"] == "Now"]


class TestFirstChange(unittest.TestCase):
    def test_each_state_leads_to_one_step_on_its_normal_page(self):
        cases = (
            (A, None, 1, "/plm/part/SAMPLE-0002-A"), (B, None, 2, "/plm/new-change/SAMPLE-0002-B"),
            (B, "Draft", 3, "/plm/change/ECO%2F1"), (B, "Rejected", 3, "/plm/change/ECO%2F1"),
            (B, "In Approval", 4, "/plm/review/ECO%2F1"), (B, "Approved", 5, "/plm/release/ECO%2F1"),
            (RELEASED, "Released", 6, "/desk/item/SAMPLE-0002"))
        for revision, state, number, page in cases:
            with self.subTest(state=state, number=number):
                (step,) = current(ask(revision, change(state) if state else None))
                self.assertEqual((step["number"], step["page"]), (number, page))
                self.assertTrue(step["mine"])

    def test_a_revision_sent_for_review_goes_back_to_draft_first(self):
        # The page that raises a change refuses it, so the guide must not lead there.
        (step,) = current(ask(dict(B, state="In Review")))
        self.assertEqual((step["number"], step["page"], step["open"]),
                         (2, "/plm/part/SAMPLE-0002-B", "Open the part"))
        self.assertIn("returns it to Draft", step["note"])
        self.assertEqual((step["role"], step["people"]), ("PLM Manager", "Cy"))  # an engineer may not
        self.assertFalse(current(ask(dict(B, state="In Review"), held=("PLM Engineer",)))[0]["mine"])

    def test_it_is_finished_when_erpnext_has_the_new_revision(self):
        result = ask(dict(RELEASED, sync_status="Synced"), change("Released"))
        self.assertTrue(result["finished"])
        self.assertEqual({step["status"] for step in result["steps"]}, {"Done"})
        self.assertEqual(result["steps"][-1]["page"], "/desk/item/SAMPLE-0002")
        self.assertFalse(ask(A)["finished"], "the loaded revision is synced too, but nothing was changed")

    def test_without_an_erpnext_role_it_ends_at_the_part(self):
        # Desk answers "Page item not found" to someone who may not read Items.
        for status in ("Queued", "Synced"):
            result = ask(dict(RELEASED, sync_status=status), change("Released"), sees_item=False)
            self.assertEqual(result["steps"][-1]["page"], "/plm/part/SAMPLE-0002-B")
            self.assertEqual(result["steps"][-1]["open"], "Open the part")
            self.assertEqual((result["item"], result["open_item"]), ("/plm/part/SAMPLE-0002-B", "Open the part"))
        self.assertIn("ERPNext role", result["item_note"])
        self.assertIsNone(ask(dict(RELEASED, sync_status="Synced"), change("Released"))["item_note"])

    def test_a_failed_or_slow_sync_is_explained(self):
        for status, words in (("Failed", "did not accept"), ("Queued", "Reload"), ("Not Synced", "Reload")):
            (step,) = current(ask(dict(RELEASED, sync_status=status), change("Released")))
            self.assertIn(words, step["note"])

    def test_only_the_person_whose_turn_it_is_gets_the_step(self):
        for revision, state, role in ((A, None, "PLM Engineer"), (B, "In Approval", "PLM Approver"),
                                      (B, "Approved", "PLM Manager")):
            eco = change(state) if state else None
            for held in ALL:
                with self.subTest(role=role, held=held):
                    (step,) = current(ask(revision, eco, held=[held]))
                    self.assertEqual(step["mine"], held == role)
                    self.assertEqual((step["role"], step["people"]), (role, PEOPLE[role][0]))

    def test_the_author_does_not_get_the_approval(self):
        (step,) = current(ask(B, change("In Approval"), decides=False))
        self.assertFalse(step["mine"])

    def test_a_role_nobody_holds_is_named_before_its_step(self):
        steps = ask(A, people=dict(PEOPLE, **{"PLM Approver": []}))["steps"]
        self.assertEqual([step["missing"] for step in steps], ["", "", "", "PLM Approver", "", ""])
        done = ask(B, change("Approved"), people=dict(PEOPLE, **{"PLM Approver": []}))["steps"]
        self.assertEqual([step["missing"] for step in done], [""] * 6)


class TestPracticeTip(unittest.TestCase):
    def test_it_shows_only_while_the_first_step_is_open(self):
        # It says to turn practice mode on before creating the revision, so later steps must not show it.
        tip, = [b for b in blocks(pages()["first-change"])
                if "before you create the revision" in str(b.get("componentProps"))]
        self.assertIn("guide.data?.now?.key === %d" % guide.REVISE, tip["visibilityCondition"])
        self.assertIn("!guide.data.practice", tip["visibilityCondition"])


if __name__ == "__main__":
    unittest.main()
