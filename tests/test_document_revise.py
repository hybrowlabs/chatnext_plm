# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""A Released document is changed through a Draft successor, never edited."""
import json
import pathlib
import sys
import types
import unittest

from tests import test_plm_document_controller as base

DOCTYPE = (pathlib.Path(__file__).resolve().parents[1]
           / "chatnext_plm/chatnext_plm/doctype/plm_document/plm_document.json")


class TestRevise(unittest.TestCase):
    tearDown = base.TestPLMDocumentController.tearDown

    def setup_doc(self, roles=("PLM Engineer",), successor=None, may_create=True, **values):
        mod = base._install_stub(list(roles), "eng@example.com")
        frappe = sys.modules["frappe"]
        self.inserted, self.notes, self.locked = [], [], []

        def has_permission(doctype, ptype="read", throw=False):
            if not may_create:
                raise PermissionError(doctype)
            return True

        def get_value(doctype, filters, field="name", for_update=False):
            if isinstance(filters, str):
                self.assertTrue(for_update)
                self.locked.append(filters)
                return filters
            # A plain read can miss a successor committed while this request waited.
            self.assertTrue(for_update, "successor lookup must be a locking read")
            self.assertEqual(filters["state"], ["!=", "Obsolete"])
            return successor

        def new_doc(doctype):
            doc = mod.PLMDocument(name=None, doc_number=None, flags=types.SimpleNamespace(plm_internal=False))
            doc.update = lambda data: doc.__dict__.update(data)

            def insert():
                doc.is_new = lambda: True
                # As the framework does: named first, then validated.
                doc.name = "PLMDOC-2"
                doc.validate()
                # doc_number is unique in the database.
                if doc.get("doc_number") == "DRW-7":
                    raise base._Throw("Duplicate entry for doc_number")
                self.inserted.append(doc)

            doc.insert = insert
            return doc

        frappe.has_permission = has_permission
        frappe.db = types.SimpleNamespace(get_value=get_value, get_single_value=lambda *a: 0)
        frappe.new_doc = new_doc
        frappe.get_doc = lambda doctype, name: types.SimpleNamespace(
            add_comment=lambda kind, text: self.notes.append((name, text)))
        doc = mod.PLMDocument(name="PLMDOC-1", state="Released", checked_out_by=None,
                              doc_number="DRW-7", title="Housing", doc_type="Drawing",
                              description="Outer shell", external_visible=1,
                              versions=[base._Row(version=1)], version=1)
        doc.doctype = "PLM Document"
        doc.__dict__.update(values)
        return mod, doc

    def test_revising_creates_a_draft_successor(self):
        _mod, doc = self.setup_doc()
        self.assertEqual(doc.revise(), "PLMDOC-2")
        [new] = self.inserted
        self.assertEqual((new.supersedes, new.doc_number, new.title, new.doc_type, new.description),
                         ("PLMDOC-1", "PLMDOC-2", "Housing", "Drawing", "Outer shell"))
        self.assertEqual((new.state, new.version, new.versions, new.file), ("Draft", 0, [], None))
        # Showing it to outside parties is decided again, and the old one is untouched.
        self.assertFalse(new.get("external_visible"))
        self.assertEqual((doc.state, doc.saved), ("Released", 0))
        self.assertEqual(self.locked, ["PLMDOC-1"])

    def test_only_a_released_document_is_revised(self):
        for state in ("Draft", "Obsolete"):
            _mod, doc = self.setup_doc(state=state)
            with self.assertRaises(base._Throw, msg=state):
                doc.revise()
            self.assertEqual(self.inserted, [])

    def test_one_successor_at_a_time(self):
        _mod, doc = self.setup_doc(successor="PLMDOC-9")
        with self.assertRaisesRegex(base._Throw, "PLMDOC-9"):
            doc.revise()
        self.assertEqual(self.inserted, [])

    def test_revising_needs_the_right_to_create(self):
        _mod, doc = self.setup_doc(may_create=False)
        with self.assertRaises(PermissionError):
            doc.revise()
        self.assertEqual(self.inserted, [])

    def test_a_user_cannot_claim_to_supersede_a_document(self):
        mod, _doc = self.setup_doc()
        new = mod.PLMDocument(name=None, supersedes="PLMDOC-1")
        new.is_new = lambda: True
        new.validate()
        self.assertIsNone(new.supersedes)

    def test_releasing_the_successor_is_noted_on_the_old_document(self):
        _mod, doc = self.setup_doc(roles=["PLM Document Controller"], state="Draft",
                                   name="PLMDOC-2", supersedes="PLMDOC-1")
        doc.release()
        [(name, text)] = self.notes
        self.assertEqual(name, "PLMDOC-1")
        self.assertIn("PLMDOC-2", text)

    def test_the_link_is_read_only_not_copied_and_listed_on_the_old_document(self):
        doctype = json.loads(DOCTYPE.read_text())
        field = next(f for f in doctype["fields"] if f["fieldname"] == "supersedes")
        self.assertEqual((field["fieldtype"], field["options"], field["read_only"], field["no_copy"]),
                         ("Link", "PLM Document", 1, 1))
        self.assertIn("supersedes", doctype["field_order"])
        self.assertIn({"link_doctype": "PLM Document", "link_fieldname": "supersedes"},
                      doctype["links"])
