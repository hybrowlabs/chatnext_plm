# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Released documents follow their part onto the ERPNext Item."""

import unittest

from tests.fake_frappe import FrappeTest, Row
from tests.stub_addin import handlers
from tests.test_extension_hooks import calls, install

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
            source = next(r for r in tables[doctype] if r["name"] == name)
            if doctype == "PLM Document":
                return Row(source)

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

    def test_a_file_that_another_app_refuses_is_kept_off_and_an_earlier_copy_removed(self):
        self.frappe.tables["PLM Document"][2]["state"] = "Released"
        self.files.refresh("P")
        self.assertEqual(self.on_item(), ["drw.pdf"])  # WIP has no File record
        install(self.frappe)
        self.files.refresh("P")
        self.assertEqual(self.on_item(), ["drw.pdf"])
        self.assertEqual(calls("item_file_filter"), [("DRW", "P"), ("WIP", "P")])
        handlers.answers["item_file_filter"] = ["DRW"]
        self.files.refresh("P")
        self.assertEqual(self.on_item(), [])
        self.files.refresh("P")
        self.assertEqual(self.on_item(), [])

    def test_a_file_that_a_document_nobody_refuses_shares_stays(self):
        self.frappe.tables["PLM Document"][2].update(state="Released", file="/private/files/drw.pdf")
        install(self.frappe)
        handlers.answers["item_file_filter"] = ["WIP"]
        self.files.refresh("P")
        self.assertEqual(self.on_item(), ["drw.pdf"])

    def test_a_filter_that_fails_changes_no_file(self):
        self.files.refresh("P")
        install(self.frappe)
        handlers.answers["item_file_filter"] = None  # "in None" raises
        with self.assertRaises(TypeError):
            self.files.refresh("P")
        self.assertEqual(self.on_item(), ["drw.pdf"])

    def test_files_and_links_of_other_records_do_not_count(self):
        tables = self.frappe.tables
        tables["PLM Item Revision"].append({"name": "Q-A", "erpnext_item": "Q", "state": "Released"})
        tables["PLM Document Link"].append({"parent": "Q-A", "parenttype": "PLM Item Revision", "document": "OTHER"})
        tables["PLM Document"] += [{"name": "OTHER", "state": "Released", "file": "/private/files/other.pdf"},
                                   {"name": "EMPTY", "state": "Released", "file": None}]
        tables["PLM Document Link"].append({"parent": "P-B", "parenttype": "PLM Item Revision", "document": "EMPTY"})
        # The same file on another Item, put there by PLM too, and on a record of another kind.
        tables["File"] += [{"name": "F2", "file_url": "/private/files/drw.pdf", "attached_to_doctype": doctype,
                            "attached_to_name": name, "attached_to_field": MARKER}
                           for doctype, name in (("Item", "Q"), ("Task", "P"))]
        tables["File"].append({"name": "F3", "file_url": "/private/files/old.pdf", "attached_to_doctype": "Item",
                               "attached_to_name": "Q", "attached_to_field": MARKER})
        self.files.refresh("P")
        mine = [r["file_url"] for r in tables["File"] if (r["attached_to_doctype"], r["attached_to_name"]) == ("Item", "P")]
        self.assertEqual(mine, ["/private/files/drw.pdf"])
        self.assertIn("F3", [r["name"] for r in tables["File"]])
        self.assertEqual(self.logged, [])

    def test_a_file_attached_elsewhere_is_used_and_a_missing_one_is_passed_over(self):
        self.frappe.tables["File"][0]["attached_to_name"] = "ANOTHER"
        self.files.refresh("P")
        self.assertEqual(self.on_item(), ["drw.pdf"])
        self.frappe.tables["File"] = []
        self.files.refresh("P")
        self.assertEqual((self.on_item(), self.logged), ([], []))

    def test_a_released_part_without_an_item_queues_nothing(self):
        self.frappe.tables["PLM Item Revision"][1]["erpnext_item"] = None
        self.files.queue_for_document("DRW")
        self.assertEqual(self.frappe.enqueued, [])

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
