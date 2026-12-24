# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Released documents follow their part onto the ERPNext Item."""

import unittest

from tests.fake_frappe import FrappeTest, Row

MARKER = "plm_released_document"


class TestItemFiles(FrappeTest):
    def setUp(self):
        super().setUp()
        self.logged = []
        tables = self.frappe.tables
        tables["PLM Item Revision"] = [
            {"name": "P-A", "erpnext_item": "P", "state": "Obsolete"},
            {"name": "P-B", "erpnext_item": "P", "state": "Released"},
        ]
        tables["PLM Document Link"] = [
            {"parent": parent, "parenttype": "PLM Item Revision", "document": document}
            for parent, document in (("P-A", "OLD"), ("P-B", "DRW"), ("P-B", "WIP"))
        ]
        tables["PLM Document"] = [
            {"name": "OLD", "state": "Released", "file": "/private/files/old.pdf"},
            {"name": "DRW", "state": "Released", "file": "/private/files/drw.pdf"},
            {"name": "WIP", "state": "Draft", "file": "/private/files/wip.pdf"},
        ]
        tables["File"] = [
            {"name": "F1", "file_url": "/private/files/drw.pdf",
             "attached_to_doctype": "PLM Document", "attached_to_name": "DRW"},
        ]

        def get_doc(doctype, name):
            source = next(r for r in tables["File"] if r["name"] == name)

            def copy(to_doctype, to_name, attached_to_field=None, ignore_permissions=False):
                tables["File"].append(dict(source, name="C%d" % len(tables["File"]),
                                           attached_to_doctype=to_doctype, attached_to_name=to_name,
                                           attached_to_field=attached_to_field))
            return Row(create_attachment_copy=copy)

        def delete_doc(doctype, name, **kwargs):
            tables["File"] = self.frappe.tables["File"] = [r for r in tables["File"] if r["name"] != name]

        self.frappe.get_doc = get_doc
        self.frappe.delete_doc = delete_doc
        self.frappe.log_error = lambda **kwargs: self.logged.append(kwargs["title"])
        self.files = self.load("integration.item_files")

    def on_item(self):
        return sorted(r["file_url"].rsplit("/", 1)[1] for r in self.frappe.tables["File"]
                      if r.get("attached_to_doctype") == "Item")

    def test_only_released_documents_of_the_released_revision_once(self):
        self.files.refresh("P")
        self.files.refresh("P")
        self.assertEqual(self.on_item(), ["drw.pdf"])

    def test_an_obsolete_document_is_removed_but_hand_attached_files_stay(self):
        self.files.refresh("P")
        self.frappe.tables["File"].append(
            {"name": "MINE", "file_url": "/files/photo.png",
             "attached_to_doctype": "Item", "attached_to_name": "P"})
        self.frappe.tables["PLM Document"][1]["state"] = "Obsolete"
        self.files.refresh("P")
        self.assertEqual(self.on_item(), ["photo.png"])

    def test_a_failed_attachment_is_logged_not_raised(self):
        def fail(*args):
            raise RuntimeError("gone")

        self.frappe.get_doc = fail
        self.files.refresh("P")
        self.assertEqual(self.logged, ["PLM could not attach DRW to Item P"])

    def test_a_document_change_queues_the_items_of_released_revisions(self):
        self.files.queue_for_document("DRW")
        self.files.queue_for_document("OLD")
        self.assertEqual([job["item"] for job in self.frappe.enqueued], ["P"])

    def test_nothing_is_queued_while_sync_is_off(self):
        self.frappe.singles[("PLM Settings", "enable_release_sync")] = 0
        self.files.queue_for_document("DRW")
        self.assertEqual(self.frappe.enqueued, [])

    def test_upgrading_attaches_documents_to_parts_synced_earlier(self):
        self.load("patches.attach_released_documents").execute()
        self.assertEqual(self.on_item(), ["drw.pdf"])

    def test_upgrading_with_sync_off_attaches_nothing(self):
        self.frappe.singles[("PLM Settings", "enable_release_sync")] = 0
        self.load("patches.attach_released_documents").execute()
        self.assertEqual(self.on_item(), [])


if __name__ == "__main__":
    unittest.main()
