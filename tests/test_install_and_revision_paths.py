# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Install and uninstall hooks; revision release, delete, history and compare."""

import json
import pathlib
import sys
import types
import unittest

from chatnext_plm.logic.custom_fields import custom_fields
from tests.fake_frappe import NOW, FrappeTest, Row

REVISION = "PLM Item Revision"
CUSTOM_FIELD_MODULE = "frappe.custom.doctype.custom_field.custom_field"


class TestNaming(unittest.TestCase):
    def test_a_controller_that_names_records_does_not_claim_a_random_name(self):
        """With "hash", Frappe retries a duplicate name and ends in a database error without a reason."""
        folder = pathlib.Path(__file__).parents[1] / "chatnext_plm/chatnext_plm/doctype"
        named = [path for path in folder.glob("*/*.py") if "def autoname(" in path.read_text()]
        self.assertIn("plm_item_revision", [path.stem for path in named])
        for path in named:
            self.assertNotIn("autoname", json.loads(path.with_suffix(".json").read_text()), path.stem)


class TestInstall(FrappeTest):
    def setUp(self):
        super().setUp()
        self.created = []
        module = types.ModuleType(CUSTOM_FIELD_MODULE)
        module.create_custom_fields = lambda fields, update=False: self.created.append((fields, update))
        sys.modules[CUSTOM_FIELD_MODULE] = module
        sys.modules.pop("chatnext_plm.install", None)
        self.install = self.load("install")

    def test_install_creates_every_custom_field_under_its_doctype(self):
        self.install.after_install()
        [(grouped, update)] = self.created
        self.assertTrue(update)  # a repeat run changes the fields instead of failing
        self.assertEqual({(dt, f["fieldname"]) for dt, fields in grouped.items() for f in fields},
                         {(f["dt"], f["fieldname"]) for f in custom_fields()})
        for fields in grouped.values():
            for field in fields:
                self.assertFalse({"doctype", "dt", "name"} & set(field))

    def test_a_second_install_releases_what_the_first_one_left(self):
        """Frappe keeps the values of a removed custom field, and a link to nothing refuses every save."""
        self.frappe.tables = {
            "Item": [{"name": "I-1", "plm_item_revision": "P-A", "plm_revision_label": "A",
                      "plm_lifecycle_state": "Released", "item_name": "Bolt"},
                     {"name": "I-2", "plm_item_revision": "Q-A", "plm_revision_label": "A",
                      "plm_lifecycle_state": "Released"}],
            "BOM": [{"name": "B-1", "plm_bom": "BOM-P-A", "plm_revision_label": "A"},
                    {"name": "B-2", "plm_bom": "BOM-Q-A", "plm_revision_label": "A"}],
            REVISION: [{"name": "Q-A"}], "PLM BOM": [{"name": "BOM-Q-A"}]}
        kept = [dict(self.frappe.tables[doctype][1]) for doctype in ("Item", "BOM")]
        self.install.after_install()
        self.assertEqual(self.frappe.tables["Item"], [
            {"name": "I-1", "plm_item_revision": None, "plm_revision_label": None,
             "plm_lifecycle_state": None, "item_name": "Bolt"}, kept[0]])
        self.assertEqual(self.frappe.tables["BOM"], [
            {"name": "B-1", "plm_bom": None, "plm_revision_label": None}, kept[1]])

    def test_uninstall_deletes_only_the_custom_fields_of_this_app(self):
        ours = [f["name"] for f in custom_fields()]
        self.frappe.tables = {"Custom Field": [{"name": ours[0]}, {"name": "Item-someone_else"}]}
        deleted = []
        self.frappe.delete_doc = lambda doctype, name, **kwargs: deleted.append((doctype, name))
        self.install.before_uninstall()
        self.assertEqual(deleted, [("Custom Field", ours[0])])


class TestRevisionPaths(FrappeTest):
    def setUp(self):
        super().setUp()
        model = types.ModuleType("frappe.model")
        document = types.ModuleType("frappe.model.document")
        document.Document = object
        naming = types.ModuleType("frappe.model.naming")
        naming.make_autoname = None
        sys.modules.update({"frappe.model": model, "frappe.model.document": document,
                            "frappe.model.naming": naming})
        self.module = self.load("chatnext_plm.doctype.plm_item_revision.plm_item_revision")

    def record(self, **values):
        doc = self.module.PLMItemRevision()
        doc.__dict__.update(values, doctype=REVISION)
        return doc

    def test_release_obsoletes_only_the_other_released_revision(self):
        self.frappe.tables = {REVISION: [
            {"name": "P-A", "part_number": "P", "state": "Released"},
            {"name": "P-B", "part_number": "P", "state": "Released"},
            {"name": "P-C", "part_number": "P", "state": "Draft"},
            {"name": "Q-A", "part_number": "Q", "state": "Released"}]}
        select = self.frappe.get_all

        def get_all(doctype, as_list=False, **kwargs):
            rows = select(doctype, **kwargs)
            return [(r.name, r.state) for r in rows] if as_list else rows

        self.frappe.get_all = get_all
        stamped = {}
        doc = self.record(name="P-B", part_number="P", state="Released",
                          db_set=lambda field, value, **kwargs: stamped.update({field: value}))
        doc.get_doc_before_save = lambda: Row(state="In Review")
        doc.on_update()
        self.assertEqual([r["state"] for r in self.frappe.tables[REVISION]],
                         ["Obsolete", "Released", "Draft", "Released"])
        self.assertEqual(stamped, {"released_on": NOW})

    def test_only_a_first_draft_can_be_deleted(self):
        self.record(state="Draft", previous_revision=None).on_trash()
        for state, previous in (("Released", None), ("Cancelled", None), ("Draft", "P-A")):
            with self.assertRaises(self.frappe.ValidationError, msg=(state, previous)):
                self.record(state=state, previous_revision=previous).on_trash()

    def test_save_refuses_an_illegal_state_change(self):
        for old, new, legal in (("Draft", "In Review", True), ("Obsolete", "Released", False),
                                ("Released", "Draft", False)):
            doc = self.record(state=new)
            doc.get_doc_before_save = lambda: Row(state=old)
            if legal:
                doc.before_save()
            else:
                with self.assertRaises(self.frappe.ValidationError, msg=(old, new)):
                    doc.before_save()

    def test_history_is_newest_first_and_only_of_the_part(self):
        self.frappe.tables = {REVISION: [
            {"name": "P-%s" % r, "part_number": part, "revision": r}
            for part, r in (("P", "B"), ("P", "AA"), ("Q", "C"), ("P", "A"))]}
        self.assertEqual([r.revision for r in self.module.get_revision_history("P")], ["AA", "B", "A"])

    def revision(self, part, title, links):
        frappe = self.frappe

        def check_permission(ptype):
            frappe.has_permission(REVISION, ptype, throw=True)

        values = Row(part_number=part, title=title, sync_error="secret")
        return Row(values, documents=[Row(document=d, usage=u) for d, u in links],
                   check_permission=check_permission, as_dict=lambda: values)

    def test_compare_reports_field_and_document_changes(self):
        records = {"P-A": self.revision("P", "Old", [("D1", "Primary"), ("D2", "Reference")]),
                   "P-B": self.revision("P", "New", [("D1", "Reference"), ("D3", "Primary")])}
        self.frappe.get_doc = lambda doctype, name: records[name]
        self.assertEqual(self.module.compare_revisions("P-A", "P-B"), {
            "fields": [{"field": "title", "label": "Title", "old": "Old", "new": "New"}],
            "documents": {"added": ["D3"], "removed": ["D2"],
                          "changed": [{"document": "D1", "old": "Primary", "new": "Reference"}]}})

    def test_compare_refuses_two_parts_and_readers_without_access(self):
        records = {"P-A": self.revision("P", "a", []), "Q-A": self.revision("Q", "b", [])}
        self.frappe.get_doc = lambda doctype, name: records[name]
        with self.assertRaises(self.frappe.ValidationError):
            self.module.compare_revisions("P-A", "Q-A")
        self.frappe.denied.add((REVISION, "read"))
        with self.assertRaises(self.frappe.PermissionError):
            self.module.compare_revisions("P-A", "P-A")
