# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Direct writes to a PLM ECO and the approver API, against a stub ``frappe``."""
import copy
import importlib
import json
import os
import sys
import types
import unittest

from tests.fake_frappe import FakeFrappe

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONTROLLER = "chatnext_plm.chatnext_plm.doctype.plm_eco.plm_eco"
STUBBED = ("frappe", "frappe.model", "frappe.model.document", "frappe.utils",
           CONTROLLER, "chatnext_plm.api.approver", "chatnext_plm.api.guard",
           "chatnext_plm.api.manager",
           "chatnext_plm.chatnext_plm.bom_data", "chatnext_plm.chatnext_plm.impact",
           "chatnext_plm.chatnext_plm.notifications")


class _Throw(Exception):
    pass


class _Row(dict):
    __getattr__ = dict.get
    __setattr__ = dict.__setitem__

    def as_dict(self):
        return self


class TestECOGuards(unittest.TestCase):
    def setUp(self):
        self.saved = {name: sys.modules.pop(name, None) for name in STUBBED}
        frappe = types.ModuleType("frappe")
        frappe._ = lambda s: s
        frappe.PermissionError = _Throw
        frappe.flags = {}

        class _Flags(dict):
            __setattr__ = dict.__setitem__

        frappe.flags = _Flags()
        frappe.db = types.SimpleNamespace(get_value=lambda *a, **k: None, get_single_value=lambda *a, **k: None)
        frappe.get_all = lambda *a, **k: []
        # ``from package import impact`` would otherwise reuse one bound to another stub.
        package = sys.modules.get("chatnext_plm.chatnext_plm")
        for module in ("impact", "notifications"):
            if package is not None and hasattr(package, module):
                delattr(package, module)
        frappe.whitelist = lambda *a, **k: (lambda f: f)
        frappe.get_all = lambda *a, **k: []
        frappe.msgprint = lambda *a, **k: None

        def throw(msg, *a, **k):
            raise _Throw(msg)

        frappe.throw = throw
        frappe.get_roles = lambda: ["PLM Approver"]
        frappe.get_hooks = lambda name: []

        class Document:
            def __init__(self, **kw):
                self.__dict__.update(kw)
                self.flags = types.SimpleNamespace()
                self._before = None

            def get(self, key):
                return getattr(self, key, None)

            def as_dict(self):
                return dict(self.__dict__)

            def get_doc_before_save(self):
                return self._before

            def save(self):
                self.validate()

        model = types.ModuleType("frappe.model")
        document = types.ModuleType("frappe.model.document")
        document.Document = Document
        utils = types.ModuleType("frappe.utils")
        utils.now_datetime = lambda: "2026-01-02 00:00:00"
        utils.getdate = lambda value=None: value
        guard = types.ModuleType("chatnext_plm.api.guard")
        # Start from the real names, which the apis import, and replace what the test controls.
        vars(guard).update({k: v for k, v in vars(importlib.import_module(guard.__name__)).items()
                            if not k.startswith("__")})
        guard.require_roles = lambda *r: None
        guard.session_roles = lambda: ["PLM Approver"]
        guard.session_user = lambda: "a@example.com"
        guard.now = utils.now_datetime
        sys.modules.update({"frappe": frappe, "frappe.model": model,
                            "frappe.model.document": document, "frappe.utils": utils,
                            guard.__name__: guard})
        frappe.session = types.SimpleNamespace(user="a@example.com")
        self.frappe = frappe
        self.cls = importlib.import_module(CONTROLLER).PLMECO

    def tearDown(self):
        for name, module in self.saved.items():
            sys.modules.pop(name, None)
            if module:
                sys.modules[name] = module

    def _eco(self, state="In Approval", approvers=("PLM Approver",)):
        doc = self.cls(
            name="ECO-1", state=state, eco_type="Design Change", reason="r",
            released_on=None, impact_summary=None,
            affected_items=[_Row(item_revision_from="P-A", item_revision_to="P-B")],
            approvals=[_Row(approver_role=r, decision="Pending") for r in approvers])
        doc._before = copy.deepcopy(doc)
        return doc

    def test_forged_approval_is_rejected(self):
        doc = self._eco()
        doc.approvals[0].decision = "Approved"
        with self.assertRaises(_Throw):
            doc.validate()

    def test_content_is_frozen_after_draft(self):
        for change in (lambda d: setattr(d, "eco_type", "Deviation"),
                       lambda d: d.affected_items[0].__setitem__("item_revision_to", "P-C")):
            doc = self._eco("Approved")
            change(doc)
            with self.assertRaises(_Throw):
                doc.validate()
        doc = self._eco("Draft", approvers=())
        doc.reason = "new"
        doc.validate()

    def test_server_owned_text_is_restored_and_new_ecos_start_clean(self):
        doc = self._eco()
        doc.impact_summary = "made up"
        doc.validate()
        self.assertIsNone(doc.impact_summary)
        doc = self._eco("Draft")
        doc._before = None
        doc.approvals[0].decision = "Approved"
        doc.validate()
        self.assertEqual(doc.approvals, [])

    def _decide(self, doc, decision, comment=None):
        self.frappe.get_doc = lambda *a: doc
        return importlib.import_module("chatnext_plm.api.approver").decide("ECO-1", decision, comment)

    def test_approver_api_advances_the_state(self):
        self.assertEqual(self._decide(self._eco(), "Approved")["state"], "Approved")
        self.assertEqual(self._decide(self._eco(), "Rejected", "no")["state"], "Rejected")
        two = self._eco(approvers=("PLM Approver", "PLM Quality Manager"))
        self.assertEqual(self._decide(two, "Approved")["state"], "In Approval")
        self.assertFalse(self.frappe.flags.get("plm_approvals_by_server"))

    def test_the_api_says_why_it_refuses_a_decision(self):
        doc = self._eco()
        for decision, comment, reason in (("Rejected", " ", "Enter a comment"),
                                          ("Maybe", "x", "must be one of")):
            with self.assertRaisesRegex(_Throw, reason):
                self._decide(doc, decision, comment)
        self.assertEqual(doc.approvals[0].decision, "Pending")

    def test_a_decision_needs_an_eco_in_approval(self):
        for state in ("Submitted", "Approved", "Released"):
            doc = self._eco(state)
            with self.assertRaisesRegex(_Throw, "not in approval"):
                self._decide(doc, "Rejected", "no")
            self.assertEqual((doc.state, doc.approvals[0].decision), (state, "Pending"))

    def test_the_workflow_cannot_reject_without_a_reason(self):
        self.frappe.get_roles = lambda user=None: ["PLM Approver"]
        for comment in (None, "  "):
            self.frappe.flags["plm_eco_comment"] = comment
            doc = self._eco()
            doc.state = "Rejected"
            with self.assertRaises(_Throw):
                doc.validate()
            self.assertEqual(doc.approvals[0].decision, "Pending")

    def test_creator_cannot_record_an_approval_on_their_own_eco(self):
        # The workflow only checks self-approval when the state changes, so a
        # decision that leaves other rows pending has to be refused by the app.
        two = ("PLM Approver", "PLM Quality Manager")
        doc = self._eco(approvers=two)
        doc.owner = doc._before.owner = "a@example.com"
        with self.assertRaises(_Throw):
            self._decide(doc, "Approved")
        self.assertEqual(doc.approvals[0].decision, "Pending")
        doc.state = "Approved"  # the desk workflow action
        with self.assertRaises(_Throw):
            doc.validate()
        self.assertEqual(doc.approvals[0].decision, "Pending")

    def test_named_requester_cannot_approve_either(self):
        doc = self._eco()
        doc.owner = doc._before.owner = "clerk@example.com"
        doc.requested_by = doc._before.requested_by = "a@example.com"
        with self.assertRaises(_Throw):
            self._decide(doc, "Approved")
        doc.state = "Approved"
        with self.assertRaises(_Throw):
            doc.validate()

    def test_requester_cannot_remove_their_name_to_approve(self):
        for state in ("Approved", "In Approval"):
            doc = self._eco()
            doc.owner = doc._before.owner = "clerk@example.com"
            doc.requested_by = doc._before.requested_by = "a@example.com"
            doc.requested_by, doc.state = None, state
            with self.assertRaises(_Throw):
                doc.validate()
        draft = self._eco("Draft", approvers=())
        draft.requested_by = "b@example.com"
        draft.validate()

    def test_changing_the_affected_items_discards_the_impact_summary(self):
        def draft():
            doc = self._eco("Draft", approvers=())
            doc.impact_summary = doc._before.impact_summary = "1 open work order"
            return doc

        doc = draft()
        doc.reason = "reworded"
        doc.affected_items[0]["disposition_of_stock"] = "Scrap"
        doc.validate()
        self.assertEqual(doc.impact_summary, "1 open work order")
        for field in ("item_revision_from", "item_revision_to", "bom_from", "bom_to"):
            doc = draft()
            doc.affected_items[0][field] = "OTHER"
            doc.validate()
            self.assertIsNone(doc.impact_summary, field)

    def test_reassignment_needs_a_holder_of_the_row_role(self):
        doc = self._eco()
        doc.approvals[0].name = "row1"
        doc._before = copy.deepcopy(doc)
        doc.check_permission = lambda ptype: None
        self.frappe.get_doc = lambda *a: doc
        self.frappe.get_roles = lambda user=None: ["PLM Approver"] if user == "b@example.com" else []
        manager = importlib.import_module("chatnext_plm.api.manager")
        with self.assertRaises(_Throw):
            manager.reassign_approver("ECO-1", "row1", "c@example.com")
        # frappe.get_roles("") answers for the session user, so blank must not reach it.
        self.frappe.get_roles = lambda user=None: ["PLM Approver"]
        with self.assertRaises(_Throw):
            manager.reassign_approver("ECO-1", "row1", "")
        self.assertIsNone(doc.approvals[0].user)
        self.frappe.db.get_value = lambda doctype, *a, **k: 1 if doctype == "User" else None
        manager.reassign_approver("ECO-1", "row1", "b@example.com")
        self.assertEqual(doc.approvals[0].user, "b@example.com")

    def test_submission_is_a_transition_the_workflow_allows(self):
        # Frappe checks the workflow after validate(), so it sees the state the controller left.
        with open(os.path.join(ROOT, "chatnext_plm", "fixtures", "workflow.json")) as fh:
            workflow = next(w for w in json.load(fh) if w["document_type"] == "PLM ECO")
        allowed = {(t["state"], t["next_state"]) for t in workflow["transitions"]
                   if t["allowed"] == "PLM Engineer"}
        requested = [t["next_state"] for t in workflow["transitions"]
                     if t["action"] == "Submit for Approval"]
        self.frappe.get_all = lambda dt, *a, **k: [_Row(role="PLM Approver")] if dt == "PLM ECO Type Role" else []
        for target in requested + ["Submitted"]:
            doc = self._eco("Draft", approvers=())
            doc.state = target
            doc.append = lambda key, row: getattr(doc, key).append(_Row(row))
            doc.validate()
            self.assertEqual(doc.state, "In Approval")
            self.assertEqual(len(doc.approvals), 1)
            self.assertIn(("Draft", doc.state), allowed)

    def test_an_impossible_state_is_refused_with_the_reason(self):
        for state in ("Released", "Bogus"):
            doc = self._eco("Draft")
            doc.state = state
            with self.subTest(state), self.assertRaisesRegex(_Throw, "cannot move from Draft to " + state):
                doc.validate()

    def test_a_change_type_without_approver_roles_cannot_be_submitted(self):
        doc = self._eco("Draft", approvers=())
        doc.state = "In Approval"
        with self.assertRaisesRegex(_Throw, "has no approver roles"):
            doc.validate()

    def test_a_decision_needs_the_recorded_approvals_behind_it(self):
        self.frappe.flags["plm_approvals_by_server"] = True
        for state in ("Approved", "Rejected"):
            doc = self._eco()
            doc.state = state
            with self.assertRaisesRegex(_Throw, "do not support this decision"):
                doc.validate()

    def test_the_stored_impact_cannot_be_written_by_a_save(self):
        doc = self._eco()
        doc.impact_json = "made up"
        doc.validate()
        self.assertIsNone(doc.impact_json)

    def test_a_later_stage_cannot_be_decided_first(self):
        doc = self._eco(approvers=("PLM Quality Manager", "PLM Approver"))
        doc.approvals[0]["stage"], doc.approvals[1]["stage"] = 1, 2
        doc._before = copy.deepcopy(doc)
        with self.assertRaisesRegex(_Throw, "No approval of this change is waiting for you"):
            self._decide(doc, "Approved")

    def test_a_draft_with_an_incomplete_effectivity_is_refused(self):
        doc = self._eco("Draft", approvers=())
        doc.effectivity_mode = "Serial"
        with self.assertRaises(_Throw):
            doc.validate()


class TestReadableBomStates(unittest.TestCase):
    def test_released_only_readers_lose_draft_states(self):
        saved = {n: sys.modules.pop(n, None) for n in ("frappe", "chatnext_plm.chatnext_plm.bom_data")}
        frappe = sys.modules["frappe"] = FakeFrappe()
        try:
            data = importlib.import_module("chatnext_plm.chatnext_plm.bom_data")
            for roles, expected in ((["PLM Viewer"], ("Released",)), (["System Manager"], data.ACTIVE_STATES),
                                    (["PLM Engineer"], data.ACTIVE_STATES)):
                frappe.get_roles = lambda: roles
                self.assertEqual(data.readable(data.ACTIVE_STATES), expected)
        finally:
            for name, module in saved.items():
                sys.modules.pop(name, None)
                if module:
                    sys.modules[name] = module


if __name__ == "__main__":
    unittest.main()
