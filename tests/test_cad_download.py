# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Model files are streamed as binary, within a set size, and every download is logged (#326)."""

import json
import pathlib
import sys
import tempfile
import types
from urllib.parse import quote

from chatnext_plm import permissions_matrix as pm
from chatnext_plm.logic import cad
from tests.fake_frappe import FrappeTest, Row

ROOT = pathlib.Path(__file__).resolve().parents[1]
DOCTYPES = ROOT / "chatnext_plm" / "chatnext_plm" / "doctype"
LOG = "PLM Document Download Log"
DATA = bytes(range(256)) * 1000


class _Response:
    def __init__(self, body, **kwargs):
        self.body, self.kwargs, self.headers = body, kwargs, _Headers()


class _Headers(dict):
    def add(self, key, value, **params):
        self[key] = (value, params)


class TestDownload(FrappeTest):
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = pathlib.Path(folder.name) / "part.stl"
        path.write_bytes(DATA)
        self.file = types.SimpleNamespace(
            owner="eng", attached_to_doctype="PLM Document", attached_to_name="D1",
            file_size=len(DATA), has_permission=lambda p: False, get_full_path=lambda: str(path))
        row = types.SimpleNamespace(version=1, file="/private/files/part.stl", checked_in_by="eng")
        self.rights = {"read"}

        def check(ptype):
            if ptype not in self.rights:
                raise self.frappe.PermissionError(ptype)

        self.row = types.SimpleNamespace(version=2, file="/private/files/part.stl", checked_in_by="eng")
        document = types.SimpleNamespace(name="D1", version=2, check_permission=check, versions=[
            row, self.row])
        self.logged = []
        self.frappe.local = types.SimpleNamespace(flags=Row())
        self.frappe.get_all = lambda *a, **k: ["F1"]

        def get_doc(*args):
            if isinstance(args[0], dict):
                return types.SimpleNamespace(insert=lambda **k: self.logged.append((args[0], k)))
            return document if args[0] == "PLM Document" else self.file

        self.frappe.get_doc = get_doc
        self.frappe.roles = [pm.VIEWER]
        werkzeug = types.ModuleType("werkzeug")
        wrappers = types.ModuleType("werkzeug.wrappers")
        wrappers.Response = _Response
        saved = {n: sys.modules.get(n) for n in ("werkzeug", "werkzeug.wrappers")}
        self.addCleanup(lambda: [sys.modules.pop(n, None) if m is None else sys.modules.update({n: m})
                                 for n, m in saved.items()])
        sys.modules.update({"werkzeug": werkzeug, "werkzeug.wrappers": wrappers})
        sys.modules.pop("chatnext_plm.integration.cad_files", None)
        # An earlier test may have left the module bound on its package, with its own stubs.
        sys.modules.get("chatnext_plm.integration", types.SimpleNamespace()).__dict__.pop("cad_files", None)
        self.api = self.load("api.cad")

    def test_the_file_is_streamed_in_chunks(self):
        response = self.api.download_model("D1")
        chunks = list(response.body)
        self.assertEqual(b"".join(chunks), DATA)
        self.assertEqual([len(c) for c in chunks[:-1]], [64 * 1024] * (len(chunks) - 1))
        self.assertGreater(len(chunks), 1)
        self.assertEqual(response.headers["Content-Length"], str(len(DATA)))
        self.assertEqual(response.headers["Content-Disposition"],
                         ("attachment", {"filename": "part.stl"}))
        self.assertEqual(response.kwargs["mimetype"], "application/octet-stream")

    def test_a_hooked_transformer_changes_the_downloaded_bytes(self):
        self.frappe.get_hooks = lambda name: ["x"] if name == "plm_document_download_transformers" else []
        self.frappe.get_attr = lambda path: lambda document, filename, content: b"stamped"
        self.file.get_content = lambda **k: DATA
        response = self.api.download_model("D1")
        self.assertEqual(b"".join(response.body), b"stamped")
        self.assertEqual(response.headers["Content-Length"], "7")
        self.assertEqual(self.logged[0][0]["file_size"], 7)

    def test_a_hooked_transformer_changes_the_downloaded_bytes(self):
        self.frappe.get_hooks = lambda name: ["x"] if name == "plm_document_download_transformers" else []
        self.frappe.get_attr = lambda path: lambda document, filename, content: b"stamped"
        self.file.get_content = lambda **k: DATA
        response = self.api.download_model("D1")
        self.assertEqual(b"".join(response.body), b"stamped")
        self.assertEqual(response.headers["Content-Length"], "7")
        self.assertEqual(self.logged[0][0]["file_size"], 7)

    def test_a_name_outside_latin_1_still_makes_a_valid_header(self):
        for name, plain in (("图纸.stl", ".stl"), ("Ölpumpe.stl", "Olpumpe.stl")):
            self.row.file = "/private/files/" + name
            disposition = self.api.download_model("D1").headers["Content-Disposition"]
            self.assertEqual(disposition, ("attachment", {
                "filename": plain, "filename*": "UTF-8''" + quote(name)}))

    def test_each_download_is_logged_and_kept_even_for_a_get_request(self):
        self.api.download_model("D1")
        self.api.download_model("D1")
        self.assertEqual(len(self.logged), 2)
        row, kwargs = self.logged[0]
        self.assertEqual(
            (row["doctype"], row["document"], row["version"], row["user"], row["file_size"]),
            (LOG, "D1", 2, "me@example.com", len(DATA)))
        self.assertTrue(kwargs["ignore_permissions"])
        self.assertTrue(self.frappe.local.flags.commit)

    def test_a_file_that_is_not_on_this_server_is_refused_without_a_log_row(self):
        self.file.get_full_path = lambda: "https://files.example.com/part.stl"
        with self.assertRaisesRegex(self.frappe.ValidationError, "not stored"):
            self.api.download_model("D1")
        self.assertEqual(self.logged, [])

    def test_access_follows_the_document(self):
        self.rights = set()
        with self.assertRaises(self.frappe.PermissionError):
            self.api.download_model("D1")
        self.rights = {"read"}
        with self.assertRaises(self.frappe.PermissionError):
            self.api.download_model("D1", version=1)
        self.assertEqual(self.logged, [])

    def test_the_size_limit_is_set_in_plm_settings(self):
        self.frappe.singles[("PLM Settings", "cad_max_file_mb")] = 1
        self.file.file_size = 1024 * 1024 + 1
        with self.assertRaisesRegex(self.frappe.ValidationError, "1 MB"):
            self.api.download_model("D1")
        self.assertEqual(self.logged, [])

    def test_the_limit_applies_to_the_file_on_disk(self):
        self.frappe.singles[("PLM Settings", "cad_max_file_mb")] = 1
        self.file.file_size = 0
        pathlib.Path(self.file.get_full_path()).write_bytes(b"0" * (1024 * 1024 + 1))
        with self.assertRaisesRegex(self.frappe.ValidationError, "1 MB"):
            self.api.download_model("D1")


class TestLimitAndLog(FrappeTest):
    def test_limit_defaults_to_25_and_never_passes_50(self):
        mb = 1024 * 1024
        self.assertEqual([cad.size_limit(v) // mb for v in (None, 0, -1, 10, 50, 500)],
                         [25, 25, 25, 10, 50, 50])
        self.assertEqual(cad.MAX_BYTES, 50 * mb)
        meta = json.loads((DOCTYPES / "plm_settings" / "plm_settings.json").read_text())
        field = next(f for f in meta["fields"] if f["fieldname"] == "cad_max_file_mb")
        self.assertEqual((field["fieldtype"], field["default"]), ("Int", "25"))

    def test_nobody_may_write_or_delete_a_log_row(self):
        meta = json.loads((DOCTYPES / "plm_document_download_log" / "plm_document_download_log.json")
                          .read_text())
        for row in meta["permissions"]:
            self.assertFalse({"write", "create", "delete"} & set(row), row)
        self.assertEqual(meta["permissions"], pm.permission_rows(LOG))
        self.assertIn(LOG, (ROOT / "chatnext_plm" / "hooks.py").read_text())

    def test_the_controller_refuses_changes_and_deletion(self):
        model = types.ModuleType("frappe.model")
        document = types.ModuleType("frappe.model.document")
        document.Document = object
        sys.modules.update({"frappe.model": model, "frappe.model.document": document})
        controller = self.load(
            "chatnext_plm.doctype.plm_document_download_log.plm_document_download_log")
        row = controller.PLMDocumentDownloadLog()
        row.is_new = lambda: True
        row.validate()
        row.is_new = lambda: False
        for method in (row.validate, row.on_trash):
            with self.assertRaises(self.frappe.ValidationError):
                method()
