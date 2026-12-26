# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""A supplier gets the current file of a shared document and nothing else."""
import types
import unittest

from chatnext_plm.demo import model
from tests.fake_frappe import FrappeTest, Row


class TestSupplierDownload(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.roles = ["PLM Supplier"]
        self.frappe.local = types.SimpleNamespace(response=types.SimpleNamespace(), flags=Row())
        self.logged = []
        self.document = {"name": "D1", "state": "Released", "external_visible": 1,
                         "file": "/private/files/drawing-b.pdf", "version": 2}
        self.frappe.tables.update({
            "PLM Supplier Share": [{"name": "S1", "user": "me@example.com", "item_revision": "A",
                                    "acknowledged": 0}],
            "PLM Item Revision": [{"name": "A", "part_number": "P", "revision": "A",
                                   "state": "Released"}],
            "PLM Document Link": [{"parent": "A", "parenttype": "PLM Item Revision",
                                   "document": "D1"}],
            "PLM Document": [self.document],
            "File": [{"name": "F1", "file_url": "/private/files/drawing-b.pdf"}]})
        def get_doc(doctype, name=None):
            if isinstance(doctype, dict):
                return types.SimpleNamespace(insert=lambda **kwargs: self.logged.append(doctype))
            return types.SimpleNamespace(get_content=lambda encodings=None: b"current")

        self.frappe.get_doc = get_doc
        self.api = self.load("api.supplier")

    def test_the_page_links_to_the_guarded_download(self):
        [document] = self.api.get_shared_parts()[0]["documents"]
        self.assertEqual(document["file"],
                         "/api/method/chatnext_plm.api.supplier.download?document=D1")

    def test_sends_the_current_file(self):
        self.api.download("D1")
        response = self.frappe.local.response
        self.assertEqual((response.type, response.filename, response.filecontent),
                         ("download", "drawing-b.pdf", b"current"))

    def test_each_download_is_logged_and_kept_even_for_a_get_request(self):
        self.api.download("D1")
        [row] = self.logged
        self.assertEqual(
            {k: row[k] for k in ("doctype", "document", "version", "file", "file_size", "user")},
            {"doctype": "PLM Document Download Log", "document": "D1", "version": 2,
             "file": "/private/files/drawing-b.pdf", "file_size": 7, "user": "me@example.com"})
        self.assertTrue(self.frappe.local.flags.commit)

    def refused(self, document="D1"):
        with self.assertRaises(self.frappe.PermissionError):
            self.api.download(document)
        self.assertFalse(vars(self.frappe.local.response))
        self.assertEqual(self.logged, [])

    def test_refuses_what_is_not_shared_released_and_visible(self):
        for change in ({"state": "Draft"}, {"state": "Obsolete"}, {"external_visible": 0},
                       {"file": "https://example.com/x.pdf"}):
            saved = dict(self.document)
            self.document.update(change)
            self.refused()
            self.document.update(saved)
        self.refused("D2")
        self.frappe.tables["PLM Item Revision"][0]["state"] = "Obsolete"
        self.refused()

    def test_refuses_a_link_to_another_site_that_has_a_file_record(self):
        self.document["file"] = self.frappe.tables["File"][0]["file_url"] = "https://example.com/x.pdf"
        self.refused()

    def test_the_log_says_whether_the_copy_was_marked(self):
        self.api.download("D1")
        self.api.extensions.transform_download = lambda document, filename, content: content + b" for S1"
        self.api.download("D1")
        self.assertEqual([bool(row["watermarked"]) for row in self.logged], [False, True])
        self.assertEqual(self.frappe.local.response.filecontent, b"current for S1")

    def test_refuses_a_document_whose_file_record_is_gone(self):
        self.frappe.tables["File"] = []
        self.refused()

    def test_refuses_another_suppliers_share(self):
        self.frappe.session.user = "other@example.com"
        self.refused()


class TestSupplierModel(TestSupplierDownload):
    """The same refusals, for the model view: ``refused`` asks get_preview instead."""

    def setUp(self):
        super().setUp()
        self.content = model.bracket_glb()
        self.share_file("/private/files/bracket-b.glb")
        file = types.SimpleNamespace(owner="eng@example.com", file_size=9,
                                     get_content=lambda encodings=None: self.content)
        logs = self.frappe.get_doc
        self.frappe.get_doc = lambda doctype, name=None: file if doctype == "File" else logs(doctype)

    def share_file(self, url):
        self.document["file"] = url
        self.frappe.tables["File"][0]["file_url"] = url
        self.frappe.tables["PLM Document Version"] = [
            {"parent": "D1", "parenttype": "PLM Document", "version": v, "file": f,
             "checked_in_by": "eng@example.com"} for v, f in ((1, "/private/files/old.glb"), (2, url))]

    def refused(self, document="D1"):
        with self.assertRaises(self.frappe.PermissionError):
            self.api.get_preview(document)
        self.assertEqual(self.logged, [])

    def test_a_model_is_read_through_the_logged_supplier_download(self):
        preview = self.api.get_preview("D1")
        self.assertEqual(preview["summary"]["format"], "GLB")
        self.assertEqual(preview["model"], "/api/method/chatnext_plm.api.supplier.download?document=D1")
        self.assertEqual(self.logged, [])  # nothing left the server yet
        self.api.download("D1")
        self.assertEqual([r["share"] for r in self.logged], ["S1"])

    def test_a_flat_drawing_leaves_at_once_and_is_logged_with_the_share(self):
        self.share_file("/private/files/plate.dxf")
        self.content = b"0\nSECTION\n2\nENTITIES\n0\nLINE\n8\n0\n10\n0\n20\n0\n11\n5\n21\n3\n0\nENDSEC\n0\nEOF\n"
        self.assertIn("LINE", self.api.get_preview("D1")["drawing"])
        self.assertEqual([(r["share"], r["version"]) for r in self.logged], [("S1", 2)])

    def test_refuses_when_no_version_row_holds_the_shared_file(self):
        self.frappe.tables["PLM Document Version"].pop()
        self.refused()

    def test_only_a_supplier_may_ask(self):
        self.frappe.roles = ["PLM Engineer"]
        self.refused()

    # What only concerns the plain download runs in the parent class.
    test_sends_the_current_file = None
    test_each_download_is_logged_and_kept_even_for_a_get_request = None
    test_the_log_says_whether_the_copy_was_marked = None


if __name__ == "__main__":
    unittest.main()
