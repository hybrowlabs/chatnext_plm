# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Who can expose a document to suppliers, and who can read a supplier share."""

import copy
import sys
import types

from tests.fake_frappe import NOW, FrappeTest, Row


class _Document:
    def __init__(self, **values):
        self.__dict__.update(values)
        self.flags = Row()
        self.meta = types.SimpleNamespace(get_label=lambda field: field)
        self._before = None

    def get(self, key):
        return getattr(self, key, None)

    def is_new(self):
        return self._before is None

    def get_doc_before_save(self):
        return self._before


class _ControllerTest(FrappeTest):
    def setUp(self):
        super().setUp()
        model = types.ModuleType("frappe.model")
        document = types.ModuleType("frappe.model.document")
        document.Document = _Document
        sys.modules.update({"frappe.model": model, "frappe.model.document": document})


class TestReleasedDocument(_ControllerTest):
    def setUp(self):
        super().setUp()
        self.controller = self.load("chatnext_plm.doctype.plm_document.plm_document")

    def _save(self, state, **changes):
        doc = self.controller.PLMDocument(
            name="DOC-1", doc_number="DOC-1", title="T", doc_type="Drawing", description="d",
            external_visible=0, state=state, versions=[])
        doc._before = copy.deepcopy(doc)
        doc.__dict__.update(changes)
        doc.validate()

    def test_only_release_roles_change_supplier_visibility_after_draft(self):
        self.frappe.roles = ["PLM Engineer"]
        self._save("Draft", external_visible=1)
        for state in ("Released", "Obsolete"):
            with self.assertRaises(self.frappe.PermissionError):
                self._save(state, external_visible=1)
        self.frappe.roles = ["PLM Document Controller"]
        self._save("Released", external_visible=1)

    def test_identity_and_description_are_fixed_after_draft(self):
        self.frappe.roles = ["PLM Manager"]
        self._save("Draft", description="new")
        for change in ({"description": "new"}, {"doc_number": "DOC-2"}, {"title": "U"}):
            with self.assertRaises(self.frappe.ValidationError):
                self._save("Released", **change)


class TestForceRelease(_ControllerTest):
    def test_the_controller_accepts_the_document_controllers_release(self):
        self.frappe.roles = ["PLM Document Controller"]
        controller = self.load("chatnext_plm.doctype.plm_document.plm_document")
        api = self.load("api.doccontrol")
        doc = controller.PLMDocument(
            name="DOC-1", doc_number="DOC-1", title="T", state="Draft", versions=[],
            checked_out_by="you@example.com", checked_out_on=NOW)
        doc._before = copy.deepcopy(doc)
        doc.check_permission = lambda ptype: None
        doc.add_comment = lambda kind, text: None
        doc.save = doc.validate
        self.frappe.get_doc = lambda *a: doc
        self.frappe.sendmail = lambda **message: None
        api.force_release_lock("DOC-1")
        self.assertIsNone(doc.checked_out_by)
        self.assertIsNone(doc.checked_out_on)


class TestSupplierShareAccess(_ControllerTest):
    def test_a_supplier_opens_only_their_own_share(self):
        hooks = self.load("hooks")
        path = hooks.has_permission["PLM Supplier Share"]
        module, function = path.rsplit(".", 1)
        check = getattr(self.load(module[len("chatnext_plm."):]), function)
        share = Row(user="a@example.com")
        self.frappe.tables["roles"] = {
            "a@example.com": ["PLM Supplier"], "b@example.com": ["PLM Supplier"],
            "m@example.com": ["PLM Manager"]}
        self.assertTrue(check(share, ptype="read", user="a@example.com"))
        self.assertFalse(check(share, ptype="read", user="b@example.com"))
        self.assertTrue(check(share, ptype="read", user="m@example.com"))
