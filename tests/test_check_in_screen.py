# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The engineer checks a document out and in on their own screen, without the desk."""
import json
import os
import re
import unittest

from tests.fake_frappe import FrappeTest, Row
from tests.test_change_screens import blocks, conditions, page_of, resources, scripts
from tests.test_studio_app import APP_DIR


def upload_component():
    with open(os.path.join(APP_DIR, "components", "CheckInFile.vue")) as handle:
        return handle.read()


class TestDocumentPage(unittest.TestCase):
    def setUp(self):
        self.page = page_of("plm-document-check-in")

    def test_reads_the_document_named_in_the_address(self):
        self.assertEqual(self.page["route"], "/document/:name")
        self.assertEqual(resources(self.page)["document"][0],
                         "chatnext_plm.api.engineer.get_document")

    def test_offers_check_out_upload_and_cancel(self):
        found = " ".join(scripts(self.page))
        for method in ("engineer.check_out", "engineer.undo_check_out"):
            self.assertIn(method, found)
        self.assertIn("document.data?.can_check_out", conditions(self.page))
        upload = next(b for b in blocks(self.page) if b["componentName"] == "CheckInFile")
        self.assertTrue(upload["isCustomVueComponent"])
        self.assertEqual(upload["visibilityCondition"], "document.data?.can_check_in")
        self.assertNotIn("/desk/", found)

    def test_the_upload_is_private_and_attached_only_by_the_check_in(self):
        source = upload_component()
        uploader = re.search(r"<FileUploader(.*?)>", source, re.S).group(1)
        self.assertIn(':private="true"', uploader)
        self.assertNotIn("docname", uploader)
        self.assertIn("chatnext_plm.api.engineer.check_in", source)

    def test_a_refused_upload_says_why(self):
        source = upload_component()
        self.assertIn('@failure="showError"', source)
        self.assertRegex(source, r"function showError\(e\) \{[^}]*error\.value = ")
        self.assertIn('<ErrorMessage :message="error" />', source)

    def test_the_same_file_can_be_chosen_again_after_a_failure(self):
        source = upload_component()
        self.assertIn(':key="failures"', source)
        self.assertRegex(source, r"function showError\(e\) \{[^}]*failures\.value\+\+")


class TestLeadingThere(unittest.TestCase):
    def test_from_the_home_and_the_part_page(self):
        for name in ("plm-engineer-home", "plm-part"):
            found = " ".join(scripts(page_of(name)))
            self.assertIn("/plm/document/", found, name)
            self.assertNotIn("/desk/plm-document/", found, name)


class TestApi(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.roles = ["PLM Engineer"]
        self.user = self.frappe.session.user
        self.calls = []
        self.document = Row(
            name="DOC-1", title="Bracket", doc_type="Drawing", state="Draft", version=1,
            checked_out_by=None,
            versions=[Row(version=1, file="/private/files/a.pdf", comment="first",
                          checked_in_by="a@example.com", checked_in_on="2026-01-01",
                          cad_summary="x")])
        self.document.check_permission = lambda ptype: self.calls.append(ptype)
        for method in ("check_out", "undo_check_out"):
            self.document[method] = lambda method=method: self.calls.append(method)
        self.document.check_in = lambda url, comment: self.calls.append((url, comment))
        self.frappe.get_doc = lambda doctype, name: self.document
        self.api = self.load("api.engineer")

    def test_shows_the_lock_and_the_versions(self):
        found = self.api.get_document("DOC-1")
        self.assertEqual((found["can_check_out"], found["can_check_in"]), (True, False))
        self.assertEqual(found["versions"][0]["file"], "/private/files/a.pdf")
        self.assertNotIn("cad_summary", found["versions"][0])
        self.assertEqual(self.calls, ["read"])

    def test_sample_data_is_marked(self):
        self.assertFalse(self.api.get_document("DOC-1")["is_sample"])
        self.document.is_sample = 1
        self.assertTrue(self.api.get_document("DOC-1")["is_sample"])

    def test_the_holder_is_shown_by_name(self):
        self.assertIsNone(self.api.get_document("DOC-1")["held_by"])
        self.document.checked_out_by = "other@example.com"
        self.assertEqual(self.api.get_document("DOC-1")["held_by"], "other@example.com")  # no name known
        self.frappe.tables["User"] = [{"name": "other@example.com", "full_name": "L. Dias"}]
        self.assertEqual(self.api.get_document("DOC-1")["held_by"], "L. Dias")
        self.assertIn("Checked out by {{ document.data?.held_by }}", json.dumps(page_of("plm-document-check-in")))

    def test_only_the_holder_is_offered_check_in(self):
        for holder, expected in ((self.user, True), ("other@example.com", False)):
            self.document.checked_out_by = holder
            found = self.api.get_document("DOC-1")
            self.assertEqual((found["can_check_out"], found["can_check_in"]), (False, expected))

    def test_actions_go_through_the_document_rules(self):
        self.api.check_out("DOC-1")
        self.api.check_in("DOC-1", "/private/files/b.pdf", "second")
        self.api.undo_check_out("DOC-1")
        self.assertEqual(self.calls,
                         ["check_out", ("/private/files/b.pdf", "second"), "undo_check_out"])

    def test_a_filter_is_not_a_document_name(self):
        for call in (self.api.check_out, self.api.undo_check_out, self.api.get_document):
            with self.assertRaises(Exception):
                call({"state": "Draft"})
        self.assertEqual(self.calls, [])

    def test_only_an_engineer(self):
        self.frappe.roles = ["PLM Viewer"]
        with self.assertRaises(self.frappe.PermissionError):
            self.api.get_document("DOC-1")


if __name__ == "__main__":
    unittest.main()
