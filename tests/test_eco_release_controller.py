# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Releasing and deciding a PLM ECO through the controller, against the fake frappe."""

import copy
import json
import sys
import types
import unittest

from tests.fake_frappe import NOW, FrappeTest, Row

CONTROLLER = "chatnext_plm.doctype.plm_eco.plm_eco"


class Line(Row):
    """A child row."""

    def as_dict(self):
        return Row(self)


class ECOControllerCase(FrappeTest):
    def setUp(self):
        super().setUp()
        case = self

        class Document:
            def __init__(self, **kw):
                self.__dict__.update(kw)
                self.__dict__.setdefault("_before", None)

            def get(self, key):
                return getattr(self, key, None)

            def as_dict(self):
                return dict(self.__dict__)

            def get_doc_before_save(self):
                return self._before

            def append(self, key, row):
                getattr(self, key).append(Line(row))

            def check_permission(self, ptype):
                pass

            def add_comment(self, kind, text):
                case.frappe.comments.append((self.name, text))

            def save(self):
                self.validate()
                self.on_update()

        model = types.ModuleType("frappe.model")
        document = types.ModuleType("frappe.model.document")
        document.Document = Document
        sys.modules.update({"frappe.model": model, "frappe.model.document": document})
        self.released = []
        self.frappe.get_hooks = lambda name: ["app.after_release"] if name == "chatnext_plm_on_eco_release" else []
        self.frappe.get_attr = lambda path: lambda doc: self.released.append(doc.name)
        self.controller = self.load(CONTROLLER)
        self.frappe.tables["PLM ECO Type"] = [{"name": "Change", "requires_impact_analysis": 0}]

    def revisions(self, *rows):
        self.frappe.tables["PLM Item Revision"] = [
            {"name": name, "part_number": name.split("-")[0], "state": state, "eco": None}
            for name, state in rows]

    def state_of(self, doctype, name):
        return self.frappe.db.get_value(doctype, name, "state")

    def eco(self, state="Approved", items=(("P-A", "P-B"),), decision="Approved"):
        doc = self.controller.PLMECO(
            name="ECO-1", state=state, eco_type="Change", reason="r", released_on=None,
            impact_summary=None, owner="author@example.com",
            affected_items=[Line(item_revision_from=a, item_revision_to=b) for a, b in items],
            approvals=[Line(approver_role="PLM Approver", decision=decision)])
        doc._before = copy.deepcopy(doc)
        self.frappe.get_doc = lambda *a: doc
        return doc


class TestRelease(ECOControllerCase):
    def setUp(self):
        super().setUp()
        self.frappe.roles = ["PLM Manager"]
        self.revisions(("P-A", "Released"), ("P-B", "Draft"), ("Q-A", "Released"))

    def test_release_swaps_the_released_revision_and_runs_the_hooks(self):
        doc = self.eco()
        self.assertEqual(self.controller.release("ECO-1"), "Released")
        self.assertEqual(self.state_of("PLM Item Revision", "P-B"), "Released")
        self.assertEqual(self.state_of("PLM Item Revision", "P-A"), "Obsolete")
        self.assertEqual(self.state_of("PLM Item Revision", "Q-A"), "Released")
        self.assertEqual(self.frappe.db.get_value("PLM Item Revision", "P-B", "eco"), "ECO-1")
        self.assertEqual(doc.released_on, NOW)
        self.assertEqual(self.released, ["ECO-1"])

    def test_only_a_manager_releases(self):
        self.eco()
        self.frappe.roles = ["PLM Engineer"]
        with self.assertRaises(self.frappe.PermissionError):
            self.controller.release("ECO-1")
        self.assertEqual(self.state_of("PLM Item Revision", "P-B"), "Draft")

    def test_release_is_blocked_without_approval_or_required_impact(self):
        self.eco(decision="Pending")
        with self.assertRaises(self.frappe.ValidationError):
            self.controller.release("ECO-1")
        self.frappe.tables["PLM ECO Type"][0]["requires_impact_analysis"] = 1
        self.eco()
        with self.assertRaises(self.frappe.ValidationError):
            self.controller.release("ECO-1")
        self.assertEqual(self.state_of("PLM Item Revision", "P-B"), "Draft")
        self.assertEqual(self.released, [])

    def test_an_unapproved_eco_cannot_be_released(self):
        for state in ("Draft", "In Approval", "Rejected", "Cancelled"):
            self.eco(state=state)
            with self.assertRaises(self.frappe.ValidationError, msg=state):
                self.controller.release("ECO-1")

    def test_one_eco_cannot_release_two_revisions_of_a_part(self):
        self.revisions(("P-A", "Released"), ("P-B", "Draft"), ("P-C", "Draft"))
        self.eco(items=(("P-A", "P-B"), (None, "P-C")))
        with self.assertRaises(self.frappe.ValidationError):
            self.controller.release("ECO-1")
        self.assertEqual(self.state_of("PLM Item Revision", "P-C"), "Draft")

    def test_two_revisions_of_a_part_are_refused_while_still_a_draft(self):
        # After Draft the items are frozen, so approvers would be left with a dead ECO.
        self.revisions(("P-B", "Draft"), ("P-C", "Draft"))
        doc = self.eco(state="Draft", items=((None, "P-B"), (None, "P-C")))
        with self.assertRaises(self.frappe.ValidationError):
            doc.validate()

    def test_boms_released_before_their_revision_retire_the_old_ones(self):
        def bom(name, revision, state="Released", bom_type="Manufacturing"):
            return {"name": name, "item_revision": revision, "state": state, "bom_type": bom_type, "plant": None}

        self.frappe.tables["PLM BOM"] = [
            bom("OLD", "P-A"), bom("NEW", "P-B"),
            bom("OLD-ENG", "P-A", bom_type="Engineering"), bom("NEW-ENG", "P-B", "Draft", "Engineering"),
            bom("OTHER", "Q-A")]
        self.eco()  # its row names no BOM: there was none when it was submitted
        self.controller.release("ECO-1")
        self.assertEqual({b["name"]: b["state"] for b in self.frappe.tables["PLM BOM"]}, {
            "OLD": "Obsolete", "NEW": "Released",
            # Its replacement is not released yet, so the part keeps it.
            "OLD-ENG": "Released", "NEW-ENG": "Draft",
            "OTHER": "Released"})

    def change_before_the_lock(self, doctype, name, state):
        """Another user's save, seen only by a locked read, as on a real database."""
        plain, self.locked = self.frappe.db.get_value, []

        def get_value(wanted, key, field="name", as_dict=False, for_update=False):
            if for_update:
                self.locked.append((wanted, key))
                if (wanted, key) == (doctype, name):
                    return state
            return plain(wanted, key, field, as_dict)
        self.frappe.db.get_value = get_value

    def test_a_revision_cancelled_meanwhile_is_not_released(self):
        self.eco()
        self.change_before_the_lock("PLM Item Revision", "P-B", "Cancelled")
        with self.assertRaisesRegex(self.frappe.ValidationError, "P-B is Cancelled"):
            self.controller.release("ECO-1")
        self.assertEqual(self.state_of("PLM Item Revision", "P-A"), "Released")
        self.assertEqual(self.released, [])

    def test_a_bom_cancelled_meanwhile_stops_the_release(self):
        self.frappe.tables["PLM BOM"] = [
            {"name": "NEW", "item_revision": "P-B", "state": "Draft", "bom_type": "Manufacturing", "plant": None}]
        doc = self.eco()
        doc.affected_items[0].bom_to = doc._before.affected_items[0].bom_to = "NEW"
        self.change_before_the_lock("PLM BOM", "NEW", "Cancelled")
        with self.assertRaisesRegex(self.frappe.ValidationError, "NEW is Cancelled"):
            self.controller.release("ECO-1")
        self.assertEqual(self.state_of("PLM Item Revision", "P-B"), "Draft")

    def test_the_states_noted_at_the_release_are_the_locked_ones(self):
        doc = self.eco()
        self.change_before_the_lock("PLM Item Revision", "P-B", "In Review")
        self.controller.release("ECO-1")
        now = {c["name"]: c["now"] for c in json.loads(doc.release_changes)}
        self.assertEqual(now, {"P-A": "Released", "P-B": "In Review"})

    def test_a_release_locks_in_a_fixed_order_and_a_preview_does_not(self):
        doc = self.eco(items=(("Q-A", "Q-B"), ("P-A", "P-B")))
        self.revisions(("Q-B", "Draft"), ("P-B", "Draft"), ("Q-A", "Released"), ("P-A", "Released"))
        self.change_before_the_lock(None, None, None)
        doc._release_plan(lock=False)
        self.assertEqual(self.locked, [])
        doc._release_plan()
        self.assertEqual([name for _, name in self.locked], ["P-A", "P-B", "Q-A", "Q-B"])

    def test_the_preview_of_a_release_locks_nothing(self):
        self.eco().title = "Swap"
        self.change_before_the_lock(None, None, None)
        self.assertEqual(self.load("api.manager").get_release_preview("ECO-1")["blockers"], [])
        self.assertEqual(self.locked, [])

    def test_a_plan_with_errors_changes_nothing(self):
        # Checked again where the revisions are written, whatever called it.
        self.revisions(("P-A", "Released"), ("P-B", "Obsolete"))
        doc = self.eco()
        with self.assertRaises(self.frappe.ValidationError):
            doc._release_affected_items()
        self.assertEqual(self.state_of("PLM Item Revision", "P-A"), "Released")
        self.assertEqual(self.state_of("PLM Item Revision", "P-B"), "Obsolete")


class TestDelete(ECOControllerCase):
    def test_only_a_draft_can_be_deleted(self):
        self.eco(state="Draft").on_trash()
        for state in ("Submitted", "In Approval", "Approved", "Rejected", "Released", "Cancelled"):
            with self.assertRaises(self.frappe.ValidationError, msg=state):
                self.eco(state=state).on_trash()


class TestDecisionByWorkflowAction(ECOControllerCase):
    def setUp(self):
        super().setUp()
        self.frappe.roles = ["PLM Approver"]

    def decide(self, decision, comment=None):
        return self.controller.decide("ECO-1", decision, comment)

    def test_decision_is_recorded_on_the_callers_row(self):
        doc = self.eco(state="In Approval", decision="Pending")
        self.assertEqual(self.decide("Approved", "fine"), "Approved")
        row = doc.approvals[0]
        self.assertEqual((row.decision, row.user, row.comment, row.decided_on),
                         ("Approved", "me@example.com", "fine", NOW))

    def test_bad_requests_are_refused(self):
        self.eco(state="In Approval", decision="Pending")
        with self.assertRaises(self.frappe.ValidationError):
            self.decide("Maybe")
        self.eco(state="Draft")
        with self.assertRaises(self.frappe.ValidationError):
            self.decide("Approved")
        self.frappe.roles = ["PLM Viewer"]
        doc = self.eco(state="In Approval", decision="Pending")
        with self.assertRaises(self.frappe.PermissionError):
            self.decide("Approved")
        self.assertEqual(doc.approvals[0].decision, "Pending")


class TestApproverQueue(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.roles = ["PLM Approver"]
        eco = {"state": "In Approval", "eco_type": "Change", "priority": "Medium",
               "requested_by": None, "owner": "author@example.com"}
        self.frappe.tables["PLM ECO"] = [
            dict(eco, name="NEW", title="n", modified="2026-01-18 00:00:00"),
            dict(eco, name="OLD", title="o", modified="2026-01-10 00:00:00"),
            dict(eco, name="MINE", title="m", modified="2026-01-01 00:00:00",
                 owner="me@example.com"),
            dict(eco, name="OTHER-ROLE", title="r", modified="2026-01-01 00:00:00"),
        ]
        self.frappe.tables["PLM ECO Approval"] = [
            {"parent": name, "parenttype": "PLM ECO", "user": None, "decision": "Pending",
             "approver_role": "PLM Quality Manager" if name == "OTHER-ROLE" else "PLM Approver"}
            for name in ("NEW", "OLD", "MINE", "OTHER-ROLE")]
        self.api = self.load("api.approver")

    def test_queue_holds_what_the_caller_can_decide_oldest_first(self):
        self.assertEqual([e["name"] for e in self.api.get_queue()], ["OLD", "NEW"])
        self.assertEqual(self.api.card_waiting_for_me()["value"], 2)
        self.assertEqual(self.api.card_oldest_waiting_days()["value"], 10)

    def test_queue_needs_an_approver_role(self):
        self.frappe.roles = ["PLM Viewer"]
        with self.assertRaises(self.frappe.PermissionError):
            self.api.get_queue()



class TestAutoRelease(ECOControllerCase):
    def setUp(self):
        super().setUp()
        self.frappe.roles = ["PLM Approver"]
        self.revisions(("P-A", "Released"), ("P-B", "Draft"))
        self.frappe.tables["PLM ECO Type"][0]["auto_release"] = 1
        self.rolled_back = []
        self.frappe.db.rollback = lambda: self.rolled_back.append(True)
        self.frappe.set_user = lambda user: setattr(self.frappe.session, "user", user)
        self.frappe.log_error = lambda **k: None

    def approve(self):
        doc = self.eco(state="In Approval", decision="Pending")
        doc.add_comment = lambda kind, text: self.frappe.comments.append((doc.name, text))
        self.controller.decide("ECO-1", "Approved")
        doc._before = copy.deepcopy(doc)
        return doc

    def run_job(self):
        self.frappe.roles = ["PLM Manager"]  # Administrator holds every role
        self.controller.auto_release("ECO-1")

    def test_approval_queues_the_release_to_run_after_commit(self):
        self.approve()
        self.assertEqual(self.frappe.enqueued, [{"name": "ECO-1", "enqueue_after_commit": True}])
        self.assertEqual(self.state_of("PLM Item Revision", "P-B"), "Draft")

    def test_nothing_is_queued_unless_the_type_asks(self):
        self.frappe.tables["PLM ECO Type"][0]["auto_release"] = 0
        self.approve()
        self.assertEqual(self.frappe.enqueued, [])

    def test_the_job_releases(self):
        doc = self.approve()
        self.run_job()
        self.assertEqual(doc.state, "Released")
        self.assertEqual(self.state_of("PLM Item Revision", "P-B"), "Released")
        self.assertEqual(self.frappe.session.user, "Administrator")

    def test_no_failure_is_reported_when_someone_else_finished_the_eco(self):
        mail = []
        self.frappe.sendmail = lambda **k: mail.append(k)
        for state in ("Released", "Cancelled"):
            doc = self.eco()
            self.frappe.tables["PLM ECO"] = [{"name": "ECO-1", "state": state}]

            def refused():
                raise self.frappe.ValidationError("modified after you have opened it")
            doc.save = refused
            self.run_job()
            with self.subTest(state):
                self.assertTrue(self.rolled_back)
                self.assertEqual((self.frappe.comments, mail), ([], []))

    def test_a_blocked_release_stays_approved_and_says_why(self):
        mail = []
        self.frappe.sendmail = lambda **k: mail.append(k)
        self.frappe.utils.get_url_to_form = lambda doctype, name: "https://site/" + name
        self.frappe.tables["Has Role"] = [{"role": "PLM Manager", "parenttype": "User", "parent": "m@example.com"}]
        self.frappe.tables["User"] = [{"name": "m@example.com", "enabled": 1}]
        self.approve()
        self.frappe.tables["PLM Item Revision"][1]["state"] = "Cancelled"
        self.frappe.tables["PLM ECO"] = [{"name": "ECO-1", "state": "Approved"}]
        self.run_job()
        self.assertEqual(self.rolled_back, [True])
        self.assertIn("P-B is Cancelled", self.frappe.comments[-1][1])
        self.assertEqual(self.released, [])
        failed = [m for m in mail if m["subject"] == "ECO-1: automatic release failed"]
        self.assertEqual([m["recipients"] for m in failed], [["m@example.com"]])
        self.assertIn("https://site/ECO-1", failed[0]["message"])

    def test_a_future_effective_date_waits_for_a_manager(self):
        doc = self.approve()
        doc.effective_date = "2026-02-01"
        self.run_job()
        self.assertEqual(doc.state, "Approved")
        self.assertIn("2026-02-01", self.frappe.comments[-1][1])

    def test_a_repeated_job_does_nothing(self):
        self.approve()
        self.run_job()
        self.run_job()
        self.assertEqual(self.released, ["ECO-1"])


if __name__ == "__main__":
    unittest.main()
