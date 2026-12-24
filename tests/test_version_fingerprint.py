# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Each document version records the SHA-256 and size of the file it was checked in with."""
import hashlib
import json
import types
import unittest
from pathlib import Path

from tests.fake_frappe import FrappeTest

DOCTYPES = Path(__file__).resolve().parents[1] / "chatnext_plm" / "chatnext_plm" / "doctype"
CONTENT = bytes(range(256)) * 1000


def meta(name):
    return json.loads((DOCTYPES / name / (name + ".json")).read_text())


class TestFingerprint(FrappeTest):
    def setUp(self):
        super().setUp()
        self.path = None
        self.frappe.tables["File"] = [{"name": "F1", "file_url": "/private/files/a.pdf"}]
        self.frappe.get_doc = lambda doctype, name: types.SimpleNamespace(
            get_full_path=lambda: self.path or "/nowhere/a.pdf",
            get_content=lambda encodings=None: CONTENT)
        self.files = self.load("integration.version_files")

    def expected(self):
        return hashlib.sha256(CONTENT).hexdigest(), len(CONTENT)

    def test_hashes_the_stored_bytes(self):
        import tempfile
        with tempfile.NamedTemporaryFile() as handle:
            handle.write(CONTENT)
            handle.flush()
            self.path = handle.name
            self.assertEqual(self.files.fingerprint("/private/files/a.pdf"), self.expected())

    def test_uses_the_file_record_when_the_bytes_are_not_on_disk(self):
        self.assertEqual(self.files.fingerprint("/private/files/a.pdf"), self.expected())

    def test_a_link_elsewhere_has_no_fingerprint(self):
        for url in ("https://example.com/a.pdf", "", None, "/private/files/unknown.pdf"):
            self.assertEqual(self.files.fingerprint(url), (None, 0))

    def test_the_patch_fills_versions_that_have_none_and_survives_a_lost_file(self):
        rows = [{"name": "v1", "file": "/private/files/a.pdf", "parenttype": "PLM Document"},
                {"name": "v2", "file": "/private/files/a.pdf", "parenttype": "PLM Document",
                 "sha256": "kept"},
                {"name": "v3", "file": "/private/files/gone.pdf", "parenttype": "PLM Document"}]
        self.frappe.tables["PLM Document Version"] = rows
        self.frappe.tables["File"].append({"name": "F2", "file_url": "/private/files/gone.pdf"})
        errors = []
        self.frappe.log_error = lambda **kwargs: errors.append(kwargs)

        def get_doc(doctype, name):
            def content(encodings=None):
                if name == "F2":
                    raise FileNotFoundError("gone")
                return CONTENT
            return types.SimpleNamespace(get_full_path=lambda: "/nowhere", get_content=content)

        self.frappe.get_doc = get_doc
        self.load("patches.hash_document_versions").execute()
        self.assertEqual((rows[0]["sha256"], rows[0]["file_size_bytes"]), self.expected())
        self.assertEqual(rows[1]["sha256"], "kept")
        self.assertNotIn("sha256", rows[2])
        self.assertEqual(len(errors), 1)


class TestSchema(unittest.TestCase):
    def test_version_fields_are_read_only_and_hold_large_files(self):
        fields = {f["fieldname"]: f for f in meta("plm_document_version")["fields"]}
        self.assertEqual(fields["sha256"]["read_only"], 1)
        self.assertEqual(fields["file_size_bytes"]["read_only"], 1)
        self.assertGreater(fields["file_size_bytes"]["length"], 11)  # a 64-bit column

    def test_the_log_records_share_address_and_watermark(self):
        fields = {f["fieldname"]: f for f in meta("plm_document_download_log")["fields"]}
        self.assertEqual(fields["share"]["options"], "PLM Supplier Share")
        self.assertEqual(fields["watermarked"]["fieldtype"], "Check")
        self.assertIn("ip_address", fields)
        self.assertTrue(all(f["read_only"] for f in fields.values()))
