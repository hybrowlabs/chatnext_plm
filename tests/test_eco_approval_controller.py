# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""ECO approval integrity, run against a minimal stub of ``frappe``."""
import copy
import importlib
import sys
import types
import unittest

MODULE = "chatnext_plm.chatnext_plm.doctype.plm_eco.plm_eco"
STUBS = ("frappe", "frappe.model", "frappe.model.document", "frappe.utils")


class _Throw(Exception):
    pass


class _Row(types.SimpleNamespace):
    def get(self, k):
        return getattr(self, k, None)

    def as_dict(self):
        return dict(vars(self))


class TestECOApprovals(unittest.TestCase):
    def setUp(self):
        self.roles = ["PLM Approver"]
        frappe = types.ModuleType("frappe")
        frappe.session = types.SimpleNamespace(user="a@example.com")
        frappe.flags = {}
        frappe.PermissionError = PermissionError
        frappe.get_roles = lambda u=None: self.roles
        frappe.get_all = lambda *a, **k: ["PLM Approver", "PLM Quality Manager"]
        frappe.whitelist = lambda *a, **k: (lambda fn: fn)
        frappe._ = lambda s: s

        def throw(msg, exc=None, **kw):
            raise (exc or _Throw)(msg)

        frappe.throw = throw

        class Document:
            def __init__(self, **kw):
                self.flags = {}
                self.before = None
                self.__dict__.update(kw)

            def get(self, k):
                return getattr(self, k, None)

            def get_doc_before_save(self):
                return self.before

            def append(self, name, row):
                base = dict(user=None, comment=None, decided_on=None)
                getattr(self, name).append(_Row(**dict(base, **row)))

            def save(self, **kw):
                self.validate()

        class Flags(dict):
            __setattr__ = dict.__setitem__

        self.flags_type = Flags
        model = types.ModuleType("frappe.model")
        document = types.ModuleType("frappe.model.document")
        document.Document = Document
        utils = types.ModuleType("frappe.utils")
        utils.now_datetime = lambda: "2026-01-01 00:00:00"
        frappe.model, model.document = model, document
        sys.modules.update(dict(zip(STUBS, (frappe, model, document, utils))))
        sys.modules.pop(MODULE, None)
        self.mod = importlib.import_module(MODULE)

    def tearDown(self):
        for k in STUBS + (MODULE,):
            sys.modules.pop(k, None)

    def _doc(self, state="Draft", approvals=()):
        item = _Row(item_revision_from="P-A", item_revision_to="P-B", bom_from=None,
                    bom_to=None, change_description="x")
        return self.mod.PLMECO(state=state, eco_type="Design", affected_items=[item],
                               reason="r", impact_summary=None, released_on=None,
                               approvals=list(approvals), flags=self.flags_type())

    def _next_save(self, doc):
        doc.before = None
        doc.before = copy.deepcopy(doc)
        doc.flags = self.flags_type()
        return doc

    def _submitted(self):
        doc = self._next_save(self._doc())
        doc.state = "Submitted"
        doc.save()
        return self._next_save(doc)

    def test_new_eco_drops_supplied_approvals(self):
        doc = self._doc(approvals=[_Row(approver_role="PLM Approver", decision="Approved")])
        doc.validate()
        self.assertEqual(doc.approvals, [])

    def test_last_approval_moves_eco_to_approved(self):
        doc = self._submitted()
        self.assertEqual(doc.record_decision("Approved"), "In Approval")
        self._next_save(doc)
        self.roles = ["PLM Quality Manager"]
        self.assertEqual(doc.record_decision("Approved"), "Approved")

    def test_rejection_needs_comment_and_rejects(self):
        doc = self._submitted()
        with self.assertRaises(_Throw):
            doc.record_decision("Rejected")
        self.assertEqual(doc.record_decision("Rejected", "wrong part"), "Rejected")

    def test_approval_rows_cannot_be_edited_directly(self):
        doc = self._submitted()
        doc.approvals[0].decision = "Approved"
        with self.assertRaises(_Throw):
            doc.save()

    def test_items_frozen_after_draft(self):
        doc = self._submitted()
        doc.affected_items[0].item_revision_to = "P-C"
        with self.assertRaises(_Throw):
            doc.save()

    def test_server_owned_fields_ignore_the_save_payload(self):
        doc = self._doc()
        doc.impact_summary = "made up"
        doc.validate()
        self.assertIsNone(doc.impact_summary)
        doc = self._submitted()
        doc.impact_summary, doc.released_on = "made up", "2026-01-01"
        doc.save()
        self.assertIsNone(doc.impact_summary)
        self.assertIsNone(doc.released_on)

    def test_reason_frozen_after_draft(self):
        doc = self._submitted()
        doc.reason = "other"
        with self.assertRaises(_Throw):
            doc.save()

    def test_row_reassigned_to_someone_else_is_not_decidable(self):
        doc = self._submitted()
        doc.approvals[0].user = "b@example.com"
        self._next_save(doc)
        with self.assertRaises(PermissionError):
            doc.record_decision("Approved")
        doc.state = "Approved"
        with self.assertRaises(PermissionError):
            doc.save()


if __name__ == "__main__":
    unittest.main()
