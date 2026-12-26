# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The change order controller at the edges of its rules (#835)."""
import copy
import types
import unittest

from tests.test_eco_release_controller import ECOControllerCase, Line


class Edges(ECOControllerCase):
    def setUp(self):
        super().setUp()
        self.frappe.roles = ["PLM Manager", "PLM Approver"]
        self.revisions(("P-A", "Released"), ("P-B", "Draft"))
        self.frappe.tables.update({"PLM ECO": [], "PLM ECR": [], "PLM BOM": []})

    def stored(self, state, **values):
        """A change order as it is stored, ready to be altered and saved."""
        doc = self.eco(state=state, decision="Pending" if state == "In Approval" else "Approved")
        doc.__dict__.update(values)
        doc._before = copy.deepcopy(doc)
        return doc

    def saved(self, doc):
        doc.save()
        doc._before = copy.deepcopy(doc)
        return doc


class TestDecide(Edges):
    def test_only_approve_and_reject_are_decisions_even_with_a_comment(self):
        for decision in ("Maybe", "Pending", "", None):
            doc = self.stored("In Approval")
            with self.subTest(decision), self.assertRaises(self.frappe.ValidationError):
                self.controller.decide("ECO-1", decision, "reason")
            self.assertEqual((doc.state, doc.approvals[0].decision), ("In Approval", "Pending"))

    def test_a_rejection_with_a_reason_is_recorded(self):
        doc = self.stored("In Approval")
        self.assertEqual(self.controller.decide("ECO-1", "Rejected", " too heavy "), "Rejected")
        self.assertEqual((doc.approvals[0].decision, doc.approvals[0].comment), ("Rejected", "too heavy"))

    def test_an_approval_without_a_comment_says_where_it_came_from(self):
        doc = self.stored("In Approval")
        self.controller.decide("ECO-1", "Approved")
        self.assertEqual(doc.approvals[0].comment, "Decided via workflow action")

    def test_cancelling_a_change_in_approval_is_not_a_decision(self):
        doc = self.stored("In Approval")
        doc.state = "Cancelled"
        self.saved(doc)
        self.assertEqual((doc.state, doc.approvals[0].decision), ("Cancelled", "Pending"))


class TestFinishTask(Edges):
    def change(self, state="Released", holder="me@example.com", status="Open"):
        self.frappe.roles = ["PLM Viewer"]
        return self.stored(state, flags=types.SimpleNamespace(ignore_permissions=False), tasks=[
            Line(name="t1", subject="Draw", assigned_to=holder, status=status),
            Line(name="t2", subject="Test", assigned_to=holder, status="Open")])

    def test_the_holder_sets_only_that_task_to_done_in_any_state(self):
        for state in ("Draft", "In Approval", "Approved", "Released"):
            doc = self.change(state)
            self.assertEqual(self.controller.finish_task("ECO-1", "t1"), "Done")
            self.assertEqual(([t.status for t in doc.tasks], doc.state), (["Done", "Open"], state))
            self.assertTrue(doc.flags.ignore_permissions)  # a reader may finish their own task

    def test_the_task_of_another_person_needs_a_manager(self):
        doc = self.change(holder="b@example.com")
        self.frappe.roles = ["PLM Engineer", "PLM Approver"]
        with self.assertRaises(self.frappe.PermissionError):
            self.controller.finish_task("ECO-1", "t1")
        self.assertEqual(doc.tasks[0].status, "Open")
        self.frappe.roles = ["PLM Manager"]
        self.assertEqual(self.controller.finish_task("ECO-1", "t1"), "Done")

    def test_a_closed_or_unknown_task_is_refused(self):
        for status, task in (("Done", "t1"), ("Cancelled", "t1"), ("Open", "gone")):
            self.change(status=status)
            with self.assertRaisesRegex(self.frappe.ValidationError, "no such open task"):
                self.controller.finish_task("ECO-1", task)

    def test_who_cannot_read_the_change_cannot_finish_its_task(self):
        doc = self.change()

        def refuse(ptype):
            self.assertEqual(ptype, "read")
            raise self.frappe.PermissionError

        doc.check_permission = refuse
        with self.assertRaises(self.frappe.PermissionError):
            self.controller.finish_task("ECO-1", "t1")
        self.assertEqual(doc.tasks[0].status, "Open")


class TestReleaseOnce(Edges):
    def test_a_system_manager_may_release(self):
        self.frappe.roles = ["System Manager"]
        self.stored("Approved")
        self.assertEqual(self.controller.release("ECO-1"), "Released")

    def test_saving_a_released_change_again_releases_nothing(self):
        doc = self.stored("Approved")
        self.controller.release("ECO-1")
        doc._before = copy.deepcopy(doc)
        self.saved(doc)
        self.assertEqual(self.released, ["ECO-1"])

    def test_the_release_guard_is_asked_about_what_is_released(self):
        asked = []
        self.controller.extensions.guard_release = lambda doctype, name: asked.append((doctype, name))
        self.stored("Approved")
        self.controller.release("ECO-1")
        self.assertEqual(asked, [("PLM Item Revision", "P-B")])

    def test_old_boms_are_retired_for_what_is_released(self):
        asked = []
        self.controller.bom_data.retire_replaced_boms = asked.append
        self.stored("Approved")
        self.controller.release("ECO-1")
        self.assertEqual(asked, ["P-B"])

    def test_the_automatic_release_is_queued_by_the_approval_only(self):
        self.frappe.tables["PLM ECO Type"][0]["auto_release"] = 1
        doc = self.stored("In Approval")
        self.saved(doc)
        self.assertEqual(self.frappe.enqueued, [])
        self.controller.decide("ECO-1", "Approved")
        doc._before = copy.deepcopy(doc)
        self.saved(doc)
        self.assertEqual(len(self.frappe.enqueued), 1)
        doc.state = "Cancelled"
        self.saved(doc)
        self.assertEqual(len(self.frappe.enqueued), 1)

    def test_the_job_releases_on_and_after_the_effective_date(self):
        self.frappe.set_user = lambda user: None
        for date in ("2026-01-20", "2026-01-01"):  # today, and a date that has passed
            self.revisions(("P-A", "Released"), ("P-B", "Draft"))
            doc = self.stored("Approved", effective_date=date)
            self.controller.auto_release("ECO-1")
            self.assertEqual(doc.state, "Released", date)


class TestCancelAndFreeze(Edges):
    """What was right when it was submitted may not hold later; the change must still close."""

    def test_a_draft_with_problems_can_be_cancelled_as_it_is(self):
        self.frappe.tables["PLM BOM"] = [{"name": "B", "item_revision": "P-B", "state": "Draft"}]
        self.revisions(("P-A", "Draft"), ("P-B", "Released"))
        for state, refused in (("Draft", True), ("Cancelled", False)):
            doc = self.stored("Draft", effectivity_mode="Serial", source_ecr="GONE")
            doc._before.source_ecr = None
            doc.state = state
            with self.subTest(state):
                if refused:
                    with self.assertRaises(self.frappe.ValidationError):
                        doc.save()
                else:
                    doc.save()
                    self.assertIsNone(doc.affected_items[0].get("bom_to"))

    def test_an_incomplete_range_alone_does_not_stop_a_cancellation(self):
        doc = self.stored("Draft", effectivity_mode="Serial")
        with self.assertRaises(self.frappe.ValidationError):
            doc.save()
        doc.state = "Cancelled"
        doc.save()

    def test_a_frozen_change_can_be_saved_after_its_items_moved_on(self):
        self.revisions(("P-A", "Draft"), ("P-B", "Obsolete"))
        doc = self.stored("In Approval", effectivity_mode="Serial")
        doc.title = "Clearer title"
        self.saved(doc)

    def test_a_change_without_items_reads_no_revisions(self):
        doc = self.stored("Draft")
        doc.affected_items = []
        read = []
        get_all = self.frappe.get_all
        self.frappe.get_all = lambda doctype, **k: read.append(doctype) or get_all(doctype, **k)
        doc.save()
        self.assertEqual(read, [])


class TestSourceRequest(Edges):
    def request(self, state="Approved", linked=None):
        self.frappe.tables["PLM ECR"] = [{"name": "ECR-1", "state": state, "linked_eco": linked}]
        return self.frappe.tables["PLM ECR"][0]

    def test_a_request_may_move_on_while_its_change_is_edited(self):
        request = self.request(state="Closed", linked="ECO-1")
        doc = self.stored("Draft", source_ecr="ECR-1")
        doc.reason = "clearer"
        self.saved(doc)
        self.assertEqual(request["linked_eco"], "ECO-1")

    def test_a_new_link_needs_an_approved_request(self):
        self.request(state="Submitted")
        doc = self.stored("Draft")
        doc.source_ecr = "ECR-1"
        with self.assertRaisesRegex(self.frappe.ValidationError, "not Approved"):
            doc.save()

    def test_a_request_is_answered_by_one_live_change(self):
        for other, refused in (({"name": "ECO-1", "state": "Draft"}, False),
                               ({"name": "ECO-2", "state": "Cancelled"}, False),
                               ({"name": "ECO-2", "state": "Draft"}, True)):
            request = self.request()
            self.frappe.tables["PLM ECO"] = [dict(other, source_ecr="ECR-1")]
            doc = self.stored("Draft")
            doc.source_ecr = "ECR-1"
            with self.subTest(other):
                if refused:
                    with self.assertRaisesRegex(self.frappe.ValidationError, "already answered by ECO-2"):
                        doc.save()
                else:
                    self.saved(doc)
                    self.assertEqual(request["linked_eco"], "ECO-1")

    def test_a_cancelled_change_frees_its_own_request_only(self):
        for linked, left in (("ECO-1", None), ("ECO-2", "ECO-2")):
            request = self.request(linked=linked)
            doc = self.stored("Draft", source_ecr="ECR-1")
            doc.state = "Cancelled"
            self.saved(doc)
            self.assertEqual(request["linked_eco"], left)


if __name__ == "__main__":
    unittest.main()
