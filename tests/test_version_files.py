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


if __name__ == "__main__":
    unittest.main()
