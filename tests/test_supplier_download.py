# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""A supplier gets the current file of a shared document and nothing else."""
import types
import unittest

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

    def test_refuses_another_suppliers_share(self):
        self.frappe.session.user = "other@example.com"
        self.refused()


if __name__ == "__main__":
    unittest.main()
