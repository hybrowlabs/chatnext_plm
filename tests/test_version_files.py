# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The files behind document versions cannot be deleted, moved or republished."""
import sys
import unittest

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

    def test_hooks_cover_reads_and_downloads(self):
        from chatnext_plm import hooks

        module = "chatnext_plm.integration.version_files."
        self.assertEqual(hooks.has_permission["File"], module + "has_permission")
        self.assertEqual(hooks.extend_doctype_class["File"], [module + "VersionFile"])


if __name__ == "__main__":
    unittest.main()
