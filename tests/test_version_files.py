# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The files behind document versions cannot be deleted, moved or republished."""
import json
import sqlite3
import sys
import types
import unittest
from unittest import mock

from tests.fake_frappe import FrappeTest, Row

URL = "/private/files/drawing.pdf"


class File(Row):
    def __init__(self, before=None, **values):
        super().__init__(dict({"name": "F1", "file_url": URL, "is_private": 1,
                               "attached_to_doctype": "PLM Document", "attached_to_name": "DOC-1"}, **values))
        self.__dict__["before"] = Row(before) if before else None

    def get_doc_before_save(self):
        return self.__dict__["before"]


class TestVersionFiles(FrappeTest):
    def setUp(self):
        super().setUp()
        sys.modules.pop("chatnext_plm.integration.version_files", None)  # bind to this stub
        self.files = self.load("integration.version_files")
        self.frappe.tables["PLM Document Version"] = [
            {"name": "v1", "parent": "DOC-1", "parenttype": "PLM Document", "file": URL}]
        self.frappe.tables["File"] = [{"name": "F1", "file_url": URL}]

    def save(self, **changes):
        stored = File()
        self.files.before_validate(File(before=dict(stored), **changes))

    def test_version_file_cannot_be_deleted(self):
        with self.assertRaises(self.frappe.ValidationError):
            self.files.on_trash(File())

    def test_version_file_cannot_be_published_replaced_or_moved(self):
        for changes in ({"is_private": 0}, {"file_url": "/private/files/other.pdf"},
                        {"attached_to_name": "DOC-2"}, {"attached_to_doctype": None, "attached_to_name": None}):
            with self.subTest(changes), self.assertRaises(self.frappe.ValidationError):
                self.save(**changes)

    def test_unchanged_save_is_allowed(self):
        self.save(file_name="Renamed.pdf")

    def test_spare_copy_of_the_same_file_can_be_removed(self):
        self.frappe.tables["File"].append({"name": "F2", "file_url": URL})
        self.files.on_trash(File(name="F2", attached_to_doctype=None, attached_to_name=None))

    def test_only_copy_is_kept_even_when_unattached(self):
        with self.assertRaises(self.frappe.ValidationError):
            self.files.on_trash(File(attached_to_doctype=None, attached_to_name=None))

    def test_other_files_are_untouched(self):
        self.files.on_trash(File(file_url="/private/files/notes.txt"))

    def test_hooks_are_registered(self):
        from chatnext_plm import hooks

        self.assertEqual(hooks.doc_events["File"], {
            "before_validate": "chatnext_plm.integration.version_files.before_validate",
            "on_trash": "chatnext_plm.integration.version_files.on_trash"})


class CoreFile(File):
    """Stands in for Frappe's File, whose own rule allows everyone who can read the document."""

    def is_downloadable(self):
        return True

    def validate_private_file_access(self):
        pass

    def is_new(self):
        return not self.get("name")


class TestEarlierVersions(FrappeTest):
    OLD = "/private/files/drawing-v1.pdf"

    def setUp(self):
        super().setUp()
        sys.modules.pop("chatnext_plm.integration.version_files", None)
        self.files = self.load("integration.version_files")
        self.frappe.tables["PLM Document"] = [{"name": "DOC-1", "file": URL}]
        self.frappe.tables["PLM Document Version"] = [
            {"name": "v1", "parent": "DOC-1", "parenttype": "PLM Document", "file": self.OLD},
            {"name": "v2", "parent": "DOC-1", "parenttype": "PLM Document", "file": URL}]
        self.writers = {"engineer@example.com"}
        self.frappe.has_permission = lambda doctype, ptype="read", doc=None, user=None, **k: (
            (doctype, ptype, doc) == ("PLM Document", "write", "DOC-1") and user in self.writers)

    def allowed(self, user, **values):
        self.frappe.session.user = user
        file = type("Extended", (self.files.VersionFile, CoreFile), {})(
            **dict({"file_url": self.OLD, "owner": "engineer@example.com"}, **values))
        by_hook = self.files.has_permission(file, "read", user)
        self.assertEqual(file.is_downloadable(), by_hook)
        return by_hook

    def test_reader_gets_only_the_current_file(self):
        self.assertFalse(self.allowed("viewer@example.com"))
        self.assertTrue(self.allowed("viewer@example.com", file_url=URL))

    def test_people_who_may_change_the_document_get_earlier_files(self):
        self.assertTrue(self.allowed("engineer@example.com", owner="other@example.com"))

    def test_uploader_keeps_the_file(self):
        self.assertTrue(self.allowed("viewer@example.com", owner="viewer@example.com"))

    def test_other_attachments_follow_frappe(self):
        self.assertTrue(self.allowed("viewer@example.com", file_url="/private/files/notes.txt"))
        self.assertTrue(self.allowed("viewer@example.com", attached_to_doctype="PLM Item Revision",
                                     attached_to_name="REV-1"))

    def test_the_rule_never_widens_access(self):
        class Refused(CoreFile):
            def is_downloadable(self):
                return False

        file = type("Extended", (self.files.VersionFile, Refused), {})(owner="engineer@example.com")
        self.frappe.session.user = "engineer@example.com"
        self.assertFalse(file.is_downloadable())

    def stored(self):
        """Both versions' File records, and a way to load them as Frappe would."""
        records = {name: type("Extended", (self.files.VersionFile, CoreFile), {})(
            name=name, file_url=url, owner="engineer@example.com") for name, url in (("F1", self.OLD), ("F2", URL))}
        self.frappe.tables["File"] = [dict(r) for r in records.values()]
        self.frappe.get_doc = lambda doctype, name: records[name]
        return records

    def register(self, user, url, name=None):
        self.stored()
        self.frappe.session.user = user
        type("Extended", (self.files.VersionFile, CoreFile), {})(
            name=name, file_url=url, attached_to_doctype=None, attached_to_name=None,
            owner=user).validate_private_file_access()

    def test_reader_cannot_register_an_earlier_file_as_their_own(self):
        spellings = (self.OLD, "https://site" + self.OLD, "https://site/" + self.OLD, "//" + self.OLD,
                     "https://site/private/files/./drawing-v1.pdf")
        for name in (None, "F9"):
            for url in spellings:
                with self.subTest(name=name, url=url), self.assertRaises(self.frappe.PermissionError):
                    self.register("viewer@example.com", url, name)

    def test_files_the_user_may_open_can_be_registered(self):
        self.register("viewer@example.com", URL)
        self.register("engineer@example.com", self.OLD)
        self.register("viewer@example.com", "/private/files/new.pdf")
        self.register("viewer@example.com", "https://site" + URL)
        self.register("viewer@example.com", "https://elsewhere.example.com" + self.OLD)
        self.register("viewer@example.com", None)

    def test_zip_leaves_out_what_the_user_may_not_open(self):
        self.stored()
        sent = []
        core = types.ModuleType("frappe.core.api.file")
        core.zip_files = lambda files: sent.append(json.loads(files))
        package = types.ModuleType("frappe.core.api")
        package.file = core
        self.frappe.parse_json, self.frappe.as_json = json.loads, json.dumps
        with mock.patch.dict(sys.modules, {
                "frappe.core": types.ModuleType("frappe.core"), "frappe.core.api": package,
                "frappe.core.api.file": core}):
            for user in ("viewer@example.com", "engineer@example.com"):
                self.frappe.session.user = user
                self.files.zip_files('["F1", "F2"]')
        self.assertEqual(sent, [["F2"], ["F1", "F2"]])

    def test_hooks_cover_reads_and_downloads(self):
        from chatnext_plm import hooks

        module = "chatnext_plm.integration.version_files."
        self.assertEqual(hooks.has_permission["File"], module + "has_permission")
        self.assertEqual(hooks.extend_doctype_class["File"], [module + "VersionFile"])
        for path in ("frappe.core.api.file.zip_files", "frappe.core.doctype.file.file.zip_files"):
            self.assertEqual(hooks.override_whitelisted_methods[path], module + "zip_files")


class TestFileList(FrappeTest):
    """The File list's condition, run on a real SQL engine."""

    ROWS = (("draft", "PLM Document", "DOC-1", "/private/files/1.pdf", 1, "engineer@example.com"),
            ("old", "PLM Document", "DOC-2", "/private/files/2a.pdf", 1, "engineer@example.com"),
            ("current", "PLM Document", "DOC-2", "/private/files/2b.pdf", 1, "engineer@example.com"),
            ("own", "PLM Document", "DOC-1", "/private/files/3.pdf", 1, "viewer@example.com"),
            ("note", "PLM Document", "DOC-2", "/private/files/note.pdf", 1, "engineer@example.com"),
            ("public", "PLM Item Revision", "REV-1", "/files/4.pdf", 0, "engineer@example.com"),
            ("draft part", "PLM Item Revision", "REV-1", "/private/files/5.pdf", 1, "engineer@example.com"),
            ("task", "Task", "T-1", "/private/files/6.pdf", 1, "engineer@example.com"),
            ("loose", None, None, "/private/files/7.pdf", 1, "engineer@example.com"))

    def setUp(self):
        super().setUp()
        for name in ("chatnext_plm.integration.version_files", "chatnext_plm.permissions"):
            sys.modules.pop(name, None)
        self.files = self.load("integration.version_files")
        self.roles = []
        self.frappe.get_roles = lambda user=None: self.roles
        self.frappe.db.escape = lambda value, percent=True: "'%s'" % str(value).replace("'", "''")
        self.frappe.has_permission = lambda doctype, ptype="read", doc=None, user=None, **k: (
            (doctype, ptype) == ("PLM Document", "write") and "PLM Engineer" in self.roles)
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript("""
            create table `tabFile` (name, attached_to_doctype, attached_to_name, file_url, is_private, owner);
            create table `tabPLM Document` (name, state, file);
            create table `tabPLM Document Version` (parent, parenttype, file);
            create table `tabPLM Item Revision` (name, state);
            create table `tabPLM BOM` (name, state);
            create table `tabPLM ECO` (name, state);
            insert into `tabPLM Document` values ('DOC-1', 'Draft', '/private/files/1.pdf'),
                ('DOC-2', 'Released', '/private/files/2b.pdf');
            insert into `tabPLM Document Version` values ('DOC-1', 'PLM Document', '/private/files/1.pdf'),
                ('DOC-2', 'PLM Document', '/private/files/2a.pdf'),
                ('DOC-2', 'PLM Document', '/private/files/2b.pdf');
            insert into `tabPLM Item Revision` values ('REV-1', 'Draft');""")
        self.db.executemany("insert into `tabFile` values (?, ?, ?, ?, ?, ?)", self.ROWS)

    def names_for(self, user, *roles):
        self.roles = list(roles)
        condition = self.files.query(user) or "1=1"
        return {row[0] for row in self.db.execute("select name from `tabFile` where " + condition)}

    def test_viewer_sees_only_files_of_visible_records_and_their_own(self):
        self.assertEqual(self.names_for("viewer@example.com", "PLM Viewer"),
                         {"current", "own", "note", "public", "task", "loose"})

    def test_reader_of_all_states_does_not_see_earlier_versions(self):
        self.assertEqual(self.names_for("approver@example.com", "PLM Approver"),
                         {row[0] for row in self.ROWS} - {"old"})

    def test_people_who_may_change_documents_see_every_file(self):
        self.assertEqual(self.files.query("Administrator"), "")
        self.assertEqual(self.names_for("other@example.com", "PLM Engineer"), {row[0] for row in self.ROWS})

    def test_other_files_stay_listed_without_a_plm_role(self):
        self.assertEqual(self.names_for("clerk@example.com", "Desk User"), {"public", "task", "loose"})

    def test_hook_is_registered(self):
        from chatnext_plm import hooks

        self.assertEqual(hooks.permission_query_conditions["File"],
                         "chatnext_plm.integration.version_files.query")


if __name__ == "__main__":
    unittest.main()
