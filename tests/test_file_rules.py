# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Who may use, open, move or delete a file that a document version records."""
import json
import sys
import types
import unittest
from unittest import mock

from chatnext_plm.logic import adoption
from tests.fake_frappe import FrappeTest, Row

OLD, NOW = "/private/files/v1.pdf", "/private/files/v2.pdf"


class StoredFile(Row):
    """Stands in for Frappe's File."""

    refused = False

    def __init__(self, before=None, **values):
        super().__init__({"name": "F1", "file_url": OLD, "is_private": 1, "owner": "engineer@example.com",
                          "attached_to_doctype": "PLM Document", "attached_to_name": "DOC-1", **values})
        self.__dict__["before"] = before

    def get_doc_before_save(self):
        return self.__dict__["before"]

    def is_downloadable(self):
        return True

    def is_new(self):
        return not self.get("name")

    def validate_private_file_access(self):
        if self.refused:
            raise PermissionError("Frappe's own rule")


class VersionFileTest(FrappeTest):
    def setUp(self):
        super().setUp()
        sys.modules.pop("chatnext_plm.integration.version_files", None)  # bind to this stub
        self.files = self.load("integration.version_files")
        self.frappe.session.user = "viewer@example.com"
        self.frappe.has_permission = lambda *args, **kwargs: False
        self.frappe.tables["PLM Document"] = [{"name": "DOC-1", "file": NOW}, {"name": "DOC-2", "file": NOW}]
        self.versions = self.frappe.tables["PLM Document Version"] = [
            {"name": "v1", "parent": "DOC-1", "parenttype": "PLM Document", "file": OLD}]
        self.stored = {}
        self.frappe.get_doc = lambda doctype, name: self.stored[name]
        self.store(StoredFile())

    def store(self, *files):
        self.stored = {f["name"]: f for f in files}
        self.frappe.tables["File"] = [dict(f) for f in files]

    def refused(self, call, *args):
        with self.assertRaises((self.frappe.ValidationError, self.frappe.PermissionError)):
            call(*args)


class TestEarlierFile(VersionFileTest):
    def test_the_person_signed_in_is_asked_about_when_nobody_is_named(self):
        self.assertFalse(self.files.has_permission(StoredFile()))
        self.frappe.session.user = "engineer@example.com"
        self.assertTrue(self.files.has_permission(StoredFile()))

    def test_a_named_person_is_asked_about_not_the_one_signed_in(self):
        self.assertTrue(self.files.has_permission(StoredFile(), "read", "engineer@example.com"))
        self.assertFalse(self.files.has_permission(StoredFile(owner="viewer@example.com"), "read", "other@example.com"))

    def test_the_list_is_limited_for_the_person_signed_in(self):
        self.frappe.db.escape = lambda value, percent=True: "'%s'" % value
        self.frappe.get_roles = lambda user=None: ["PLM Viewer"]
        self.assertIn("'viewer@example.com'", self.files.query())

    def test_a_record_of_another_kind_with_the_same_name_is_not_the_document(self):
        self.assertTrue(self.files.has_permission(StoredFile(attached_to_doctype="Task")))

    def test_only_a_version_of_the_same_document_is_an_earlier_one(self):
        self.assertTrue(self.files.has_permission(StoredFile(attached_to_name="DOC-2")))

    def extended(self, **values):
        return type("Extended", (self.files.VersionFile, StoredFile), {})(**values)

    def test_frappes_own_refusal_stands(self):
        file = self.extended(name=None, file_url="/private/files/new.pdf")
        file.validate_private_file_access()
        type(file).refused = True
        with self.assertRaisesRegex(PermissionError, "own rule"):
            file.validate_private_file_access()

    def test_a_file_does_not_stand_in_its_own_way(self):
        self.store(self.extended())
        self.extended().validate_private_file_access()
        self.refused(self.extended(name="F9").validate_private_file_access)

    def test_the_zip_takes_names_only(self):
        """A dictionary in place of a name would be loaded as a new record."""
        sent = []
        core = types.ModuleType("frappe.core.api.file")
        core.zip_files = lambda files: sent.append(json.loads(files))
        package = types.ModuleType("frappe.core.api")
        package.file = core
        self.store(StoredFile(owner="viewer@example.com"))
        self.frappe.parse_json, self.frappe.as_json = json.loads, json.dumps
        with mock.patch.dict(sys.modules, {"frappe.core": types.ModuleType("frappe.core"),
                                           "frappe.core.api": package, "frappe.core.api.file": core}):
            self.files.zip_files('["F1", {"doctype": "File"}, ["F1"], 7]')
        self.assertEqual(sent, [["F1"]])


class TestCheckIn(VersionFileTest):
    def usable(self, may_read=False, **values):
        self.store(StoredFile(has_permission=lambda ptype: may_read, **values))
        self.files.check_usable("DOC-1", OLD)

    def test_an_upload_an_own_copy_and_a_readable_file_are_accepted(self):
        self.usable(owner="viewer@example.com", attached_to_name=None)
        self.usable()
        self.usable(may_read=True, attached_to_doctype="Task")

    def test_a_file_of_another_record_is_refused(self):
        self.refused(lambda: self.usable(attached_to_name="DOC-2"))
        self.refused(lambda: self.usable(attached_to_doctype="Task"))

    def test_a_path_without_a_file_is_refused(self):
        self.refused(self.files.check_usable, "DOC-1", "/private/files/unknown.pdf")

    def test_a_link_or_nothing_is_not_looked_up(self):
        for url in (None, "", "https://example.com/a.pdf", "http://example.com/a.pdf"):
            self.files.check_usable("DOC-1", url)

    def test_a_stored_link_is_never_opened(self):
        self.store(StoredFile(file_url="https://example.com/a.pdf"))
        self.stored.clear()  # opening it would fail
        self.assertEqual(self.files.fingerprint("https://example.com/a.pdf"), (None, 0))

    def test_text_content_is_hashed_as_utf_8(self):
        self.store(StoredFile(get_full_path=lambda: "/nowhere", get_content=lambda encodings: "Ä"))
        self.assertEqual(self.files.fingerprint(OLD)[1], 2)


class TestMoveAndDelete(VersionFileTest):
    def save(self, before, **changes):
        self.files.before_validate(StoredFile(**{**before, **changes}, before=before))

    def test_a_new_file_and_a_loose_copy_may_be_attached(self):
        self.files.before_validate(StoredFile())
        loose = StoredFile(attached_to_doctype=None, attached_to_name=None)
        self.save(loose, attached_to_doctype="Task", attached_to_name="T-1")
        self.save(StoredFile(attached_to_doctype="Task"), attached_to_name="T-2")
        self.save(StoredFile(attached_to_name="DOC-2"), attached_to_name="DOC-3")
        self.refused(lambda: self.save(loose, is_private=0))

    def test_the_documents_own_copy_stays_even_when_there_is_another(self):
        self.store(StoredFile(), StoredFile(name="F2", attached_to_doctype="Task", attached_to_name="DOC-1"))
        self.refused(self.files.on_trash, self.stored["F1"])
        self.files.on_trash(self.stored["F2"])

    def test_a_file_with_other_content_is_not_a_copy(self):
        loose = StoredFile(attached_to_doctype=None, attached_to_name=None)
        self.store(loose, StoredFile(name="F2", file_url=NOW))
        self.refused(self.files.on_trash, loose)

    def test_a_folder_is_not_the_file_of_a_version_without_one(self):
        self.versions.append({"name": "v2", "parent": "DOC-1", "parenttype": "PLM Document", "file": None})
        self.files.on_trash(StoredFile(file_url=None))


class TestItemFilesOfOneItem(FrappeTest):
    def test_documents_of_another_item_are_not_attached(self):
        copied = []
        tables = self.frappe.tables
        tables["PLM Item Revision"] = [{"name": n + "-A", "erpnext_item": n, "state": "Released"} for n in "PQ"]
        tables["PLM Document Link"] = [{"parent": n + "-A", "parenttype": "PLM Item Revision", "document": "D" + n}
                                       for n in "PQ"]
        tables["PLM Document"] = [{"name": "D" + n, "state": "Released", "file": "/private/files/%s.pdf" % n}
                                  for n in "PQ"]
        tables["File"] = [{"name": "F" + n, "file_url": "/private/files/%s.pdf" % n} for n in "PQ"]
        self.frappe.get_doc = lambda doctype, name: Row(
            create_attachment_copy=lambda doctype, item, **kwargs: copied.append((name, item)))
        self.load("integration.item_files").refresh("P")
        self.assertEqual(copied, [("FP", "P")])


class TestAdoptedValues(unittest.TestCase):
    def plan(self, item=None, **bom):
        items = [{"item_code": code, "item_name": "Pump", "item_group": "Products", "stock_uom": "Nos"}
                 for code in ("FG", "RAW")]
        items[0].update(item or {})
        return adoption.plan_adoption(items, [{
            "name": "BOM-1", "item": "FG", "docstatus": 1, "is_active": 1, "quantity": 4,
            "items": [{"item_code": "RAW", "qty": 1, "uom": "Nos"}], **bom}])

    def test_a_part_takes_the_items_name_or_else_its_code(self):
        self.assertEqual(self.plan()["revisions"][0]["title"], "Pump")
        self.assertEqual(self.plan({"item_name": None})["revisions"][0]["title"], "FG")

    def test_a_bom_keeps_the_quantity_it_makes(self):
        self.assertEqual(self.plan()["boms"][0]["quantity"], 4)
        self.assertEqual(self.plan(quantity=None)["boms"][0]["quantity"], 1)

    def test_a_bom_that_plm_made_is_not_adopted_again(self):
        found = self.plan(plm_bom="FG-A-Manufacturing")
        self.assertEqual((found["boms"], [s["name"] for s in found["skipped"]]), ([], ["BOM-1"]))


if __name__ == "__main__":
    unittest.main()
