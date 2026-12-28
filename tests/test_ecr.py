# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Change requests: intake, review, and the one change order that answers each."""
import copy
import json
import sys
import types
import unittest
from pathlib import Path

from tests.fake_frappe import FrappeTest
from tests.test_eco_release_controller import ECOControllerCase

APP = Path(__file__).resolve().parents[1] / "chatnext_plm"


class TestChangeRequest(FrappeTest):
    def setUp(self):
        super().setUp()
        model = types.ModuleType("frappe.model")
        document = types.ModuleType("frappe.model.document")

        class Document:
            def __init__(self, before=None, **kw):
                self.__dict__.update(kw)
                self._before = before

            def get(self, key):
                return getattr(self, key, None)

            def get_doc_before_save(self):
                return self._before

        document.Document = Document
        sys.modules.update({"frappe.model": model, "frappe.model.document": document})
        self.controller = self.load("chatnext_plm.doctype.plm_ecr.plm_ecr")

    def request(self, before=None, **values):
        fields = dict(name="ECR-1", title="Crack", state="Draft", linked_eco=None, severity="High",
                      source_type="Customer", problem_statement="It cracks")
        fields.update(values)
        return self.controller.PLMECR(before=before, **fields)

    def saved(self, **values):
        before = self.request(**values)
        doc = self.request(**values)
        doc._before = before
        return doc

    def workflow(self):
        """Stand in for Frappe's apply_workflow, which refuses who may not take the action."""
        self.applied = []

        def apply_workflow(doc, action):
            self.applied.append((doc.name, action, self.frappe.flags.plm_ecr_reason))
            doc.state = "Rejected"
            return doc

        module = types.ModuleType("frappe.model.workflow")
        module.apply_workflow = apply_workflow
        sys.modules["frappe.model.workflow"] = module
        self.frappe.tables = {"PLM ECR": [{"name": "ECR-1", "state": "Submitted"}]}

    def test_a_rejection_goes_through_the_workflow_and_keeps_the_reason(self):
        self.workflow()
        self.assertEqual(self.controller.reject("ECR-1", " No <drawing> "), "Rejected")
        self.assertEqual(self.applied, [("ECR-1", "Reject", "No <drawing>")])
        self.assertEqual(self.frappe.comments, [("ECR-1", "Rejected: No &lt;drawing&gt;")])

    def test_a_rejection_needs_a_reason(self):
        self.workflow()
        for reason in (None, "  "):
            with self.assertRaises(self.frappe.ValidationError):
                self.controller.reject("ECR-1", reason)
        self.assertEqual(self.applied, [])

    def test_a_new_request_is_an_unlinked_draft(self):
        doc = self.request(state="Approved", linked_eco="ECO-9")
        doc.validate()
        self.assertEqual((doc.state, doc.linked_eco), ("Draft", None))

    def test_the_link_to_the_change_order_is_not_taken_from_the_payload(self):
        doc = self.saved(state="Approved", linked_eco="ECO-1")
        doc.linked_eco = "ECO-9"
        doc.validate()
        self.assertEqual(doc.linked_eco, "ECO-1")

    def test_only_a_request_with_a_change_order_must_wait_for_its_cancellation(self):
        doc = self.saved(state="Approved")
        doc.state = "Cancelled"
        doc.validate()
        doc = self.saved(state="Approved", linked_eco="ECO-1")
        doc.validate()
        doc.state = "Cancelled"
        with self.assertRaisesRegex(self.frappe.ValidationError, "ECO-1"):
            doc.validate()

    def test_what_was_reviewed_cannot_be_changed(self):
        for state in ("Submitted", "Approved", "Rejected", "Cancelled"):
            doc = self.saved(state=state)
            doc.problem_statement = "Something else"
            with self.assertRaises(self.frappe.ValidationError, msg=state):
                doc.validate()
        doc = self.saved()
        doc.problem_statement = "Something else"
        doc.validate()

    def test_cannot_cancel_while_a_change_order_answers_it(self):
        doc = self.saved(state="Approved", linked_eco="ECO-1")
        doc.state = "Cancelled"
        with self.assertRaises(self.frappe.ValidationError):
            doc.validate()

    def test_only_a_draft_or_cancelled_request_can_be_deleted(self):
        self.request().on_trash()
        self.request(state="Cancelled").on_trash()
        with self.assertRaises(self.frappe.ValidationError):
            self.request(state="Rejected").on_trash()


class TestChangeOrderAnswersARequest(ECOControllerCase):
    def setUp(self):
        super().setUp()
        self.ecr = {"name": "ECR-1", "state": "Approved", "linked_eco": None}
        self.frappe.tables["PLM ECR"] = [self.ecr]
        self.frappe.tables["PLM ECO"] = []

    def order(self, source="ECR-1", was=None, state="Draft"):
        doc = self.eco(state=state, items=(), decision="Pending")
        doc.source_ecr = was
        doc._before = copy.deepcopy(doc)
        doc.source_ecr = source
        return doc

    def test_linking_marks_the_request(self):
        doc = self.order()
        doc.validate()
        doc.on_update()
        self.assertEqual(self.ecr["linked_eco"], "ECO-1")

    def test_only_an_approved_request_can_be_answered(self):
        for state in ("Draft", "Submitted", "Rejected", "Cancelled"):
            self.ecr["state"] = state
            with self.assertRaises(self.frappe.ValidationError, msg=state):
                self.order().validate()

    def test_one_live_change_order_per_request(self):
        self.frappe.tables["PLM ECO"] = [{"name": "ECO-0", "source_ecr": "ECR-1", "state": "Rejected"}]
        with self.assertRaises(self.frappe.ValidationError):
            self.order().validate()
        self.frappe.tables["PLM ECO"][0]["state"] = "Cancelled"
        self.order().validate()

    def test_a_change_order_saved_while_waiting_for_the_lock_is_seen(self):
        # The list still shows the start of the transaction, the locked request does not.
        self.ecr["linked_eco"] = "ECO-0"
        with self.assertRaises(self.frappe.ValidationError):
            self.order().validate()

    def test_a_link_to_this_or_a_cancelled_change_order_does_not_block(self):
        self.ecr["linked_eco"] = "ECO-1"
        self.order().validate()
        self.ecr["linked_eco"] = "ECO-0"
        self.frappe.tables["PLM ECO"] = [{"name": "ECO-0", "source_ecr": "ECR-1", "state": "Cancelled"}]
        self.order().validate()

    def test_unlinking_frees_the_request(self):
        self.ecr["linked_eco"] = "ECO-1"
        doc = self.order(source=None, was="ECR-1")
        doc.validate()
        doc.on_update()
        self.assertIsNone(self.ecr["linked_eco"])

    def test_cancelling_or_deleting_the_change_order_frees_the_request(self):
        for act in ("cancel", "delete"):
            self.ecr["linked_eco"] = "ECO-1"
            doc = self.order(was="ECR-1")
            if act == "cancel":
                doc.state = "Cancelled"
                doc.on_update()
            else:
                doc.on_trash()
            self.assertIsNone(self.ecr["linked_eco"], act)

    def test_another_change_orders_link_is_left_alone(self):
        self.ecr["linked_eco"] = "ECO-2"
        self.order(source=None, was="ECR-1").on_update()
        self.assertEqual(self.ecr["linked_eco"], "ECO-2")

    def test_the_request_is_fixed_once_the_change_order_leaves_draft(self):
        doc = self.order(source="ECR-2", was="ECR-1", state="Approved")
        with self.assertRaises(self.frappe.ValidationError):
            doc.validate()


class TestWiring(unittest.TestCase):
    def test_workflow_lets_nobody_approve_their_own_request(self):
        flows = json.loads((APP / "fixtures" / "workflow.json").read_text())
        flow = next(w for w in flows if w["document_type"] == "PLM ECR")
        deciding = [t for t in flow["transitions"] if t["action"] in ("Approve", "Reject")]
        self.assertEqual({t["allowed"] for t in deciding}, {"PLM Manager", "PLM Quality Manager"})
        self.assertTrue(all(t["allow_self_approval"] == 0 for t in deciding))
        hooks = (APP / "hooks.py").read_text()
        self.assertIn("PLM ECR Workflow", hooks)
