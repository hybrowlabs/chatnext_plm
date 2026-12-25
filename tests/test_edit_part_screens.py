# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The engineer edits a Draft part and adds a document to it, without the desk."""
import os
import unittest

from tests.fake_frappe import FrappeTest, Row
from tests.test_change_screens import blocks, page_of, scripts
from tests.test_studio_app import APP_DIR


class TestPages(unittest.TestCase):
    def test_the_part_page_offers_both_to_a_draft_and_no_desk(self):
        page = page_of("plm-part")
        buttons = {b["componentProps"].get("label"): b for b in blocks(page)
                   if b["componentName"] == "Button"}
        for label, route in (("Edit details", "/plm/edit-part/"),
                             ("Add document", "/plm/add-document/")):
            self.assertIn(route, buttons[label]["componentEvents"]["click"]["script"])
            self.assertEqual(buttons[label]["visibilityCondition"], "part.data?.can_raise_change")
        self.assertNotIn("/desk/", " ".join(scripts(page)))

    def test_the_edit_page_holds_the_form(self):
        page = page_of("plm-edit-part")
        self.assertEqual(page["route"], "/edit-part/:name")
        form = next(b for b in blocks(page) if b["componentName"] == "EditPartForm")
        self.assertTrue(form["isCustomVueComponent"])

    def test_the_form_sends_the_description_only_when_it_was_changed(self):
        with open(os.path.join(APP_DIR, "components", "EditPartForm.vue")) as handle:
            source = handle.read()
        self.assertIn("chatnext_plm.api.engineer.save_part", source)
        self.assertIn("if (form.description !== loaded) values.description", source)
        self.assertIn("{ values, name: props.part, modified }", source)

    def test_the_form_sets_the_class_and_its_attributes(self):
        with open(os.path.join(APP_DIR, "components", "EditPartForm.vue")) as handle:
            source = handle.read()
        self.assertIn("chatnext_plm.api.engineer.get_class_attributes", source)
        self.assertIn("values.class_attributes", source)
        # Without the attribute list, a save would empty the stored values.
        self.assertIn(':disabled="!schemaReady"', source)

    def test_adding_a_document_opens_its_check_in_screen(self):
        page = page_of("plm-add-document")
        self.assertEqual(page["route"], "/add-document/:name")
        create = next(s for s in scripts(page) if "engineer.add_document" in s)
        for value in ("title.value", "doc_type.value", "usage.value", "/plm/document/"):
            self.assertIn(value, create)


class TestBuiltIns(unittest.TestCase):
    """Errors, loading and fields come from frappe-ui, not from hand-built markup."""

    def source(self, name):
        with open(os.path.join(APP_DIR, "components", name)) as handle:
            return handle.read()

    def test_messages_are_built_ins(self):
        for name in ("EditPartForm.vue", "CheckInFile.vue", "CadView.vue"):
            source = self.source(name)
            self.assertIn('<ErrorMessage :message="error" />', source)
            self.assertNotIn("<p ", source)
        self.assertIn("<LoadingText", self.source("EditPartForm.vue"))
        self.assertIn('label="What changed? (optional)"', self.source("CheckInFile.vue"))

    def test_the_edit_form_is_one_column_that_can_be_left(self):
        source = self.source("EditPartForm.vue")
        self.assertIn("max-width: 576px", source)
        self.assertIn('variant="ghost" label="Cancel"', source)


class TestAddDocument(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.roles = ["PLM Engineer"]
        self.done = []
        self.part = Row(name="P-A", state="Draft")
        self.part.check_permission = lambda ptype: self.done.append(ptype)
        self.part.append = lambda table, row: self.done.append((table, row))
        self.part.save = lambda: self.done.append("save")
        self.document = Row()
        self.document.insert = lambda: self.document.update(name="DOC-9")
        self.frappe.get_doc = lambda doctype, name: self.part
        self.frappe.new_doc = lambda doctype: self.document
        self.api = self.load("api.engineer")

    def test_creates_the_document_and_links_it(self):
        self.assertEqual(self.api.add_document("P-A", "Drawing of it", "Drawing", "Primary"), "DOC-9")
        self.assertEqual((self.document.title, self.document.doc_type), ("Drawing of it", "Drawing"))
        self.assertEqual(self.done, ["write", ("documents", {"document": "DOC-9", "usage": "Primary"}),
                                     "save"])

    def test_refused_for_a_part_that_is_not_draft(self):
        self.part.state = "Released"
        with self.assertRaises(Exception):
            self.api.add_document("P-A", "Late", "Drawing")
        self.assertNotIn("title", self.document)

    def test_only_an_engineer(self):
        self.frappe.roles = ["PLM Viewer"]
        with self.assertRaises(self.frappe.PermissionError):
            self.api.add_document("P-A", "No", "Drawing")


if __name__ == "__main__":
    unittest.main()
