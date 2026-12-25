# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""The document controller's custom screens (docs/12): release, share, shares."""
import unittest

from tests.fake_frappe import FrappeTest, Row


class NewShare(Row):
    name = "SHARE-1"

    def __init__(self, inserted):
        super().__init__()
        self.__dict__["_inserted"] = inserted

    def insert(self):
        self.__dict__["_inserted"].append(dict(self))


class TestDocControlScreens(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.roles = ["PLM Document Controller"]
        part = {"part_number": "P1", "title": "Bracket"}
        self.frappe.tables.update({
            "PLM Document": [
                {"name": "ready", "state": "Draft", "version": 2, "checked_out_by": None},
                {"name": "empty", "state": "Draft", "version": 0, "checked_out_by": None},
                {"name": "held", "state": "Draft", "version": 1, "checked_out_by": "a@example.com"},
                {"name": "done", "state": "Released", "version": 1, "checked_out_by": None}],
            "PLM Item Revision": [
                dict(part, name="P1-A", revision="A", state="Obsolete"),
                dict(part, name="P1-B", revision="B", state="Released")],
            "PLM Supplier Share": [
                {"name": "s1", "user": "s@example.com", "item_revision": "P1-A", "acknowledged": 1}],
            "Has Role": [{"role": "PLM Supplier", "parenttype": "User", "parent": "s@example.com"}],
            "User": [{"name": "s@example.com", "enabled": 1}]})
        self.inserted = []
        self.frappe.new_doc = lambda doctype: NewShare(self.inserted)
        self.api = self.load("api.doccontrol")

    def test_lists_drafts_that_have_a_file_version_and_no_check_out(self):
        self.assertEqual([d["name"] for d in self.api.get_documents_to_release()], ["ready"])

    def test_a_long_list_shows_the_first_hundred_and_counts_them_all(self):
        self.frappe.tables["PLM Document"] = [
            {"name": "D%03d" % i, "state": "Draft", "version": 1, "checked_out_by": None}
            for i in range(130)]
        self.assertEqual([d["name"] for d in self.api.get_documents_to_release()],
                         ["D%03d" % i for i in range(100)])
        self.assertEqual(self.api.card_documents_to_release()["value"], 130)

    def test_the_unlinked_list_shows_at_most_fifty(self):
        self.frappe.tables["PLM Document"] = [
            {"name": "D%03d" % i, "state": "Draft"} for i in range(60)]
        self.assertEqual([d["name"] for d in self.api.get_unlinked_documents()],
                         ["D%03d" % i for i in range(50)])

    def test_only_the_controller_gets_the_number_to_release(self):
        self.frappe.roles = ["PLM Engineer"]
        with self.assertRaises(self.frappe.PermissionError):
            self.api.card_documents_to_release()

    def _link_drawing(self):
        self.frappe.tables.update({
            "PLM Document Link": [{"parent": "P1-B", "parenttype": "PLM Item Revision",
                                   "document": "ready"}],
            "PLM Document Version": [
                {"parent": "ready", "parenttype": "PLM Document", "version": 1,
                 "checked_in_by": "old@example.com", "file_size_bytes": 10},
                {"parent": "ready", "parenttype": "PLM Document", "version": 2,
                 "checked_in_by": "a@example.com", "file_size_bytes": 214}],
            "User": [{"name": "a@example.com", "full_name": "Asha Rao"}]})
        self.frappe.tables["PLM Document"][0].update(
            title="Drawing", file="/private/files/b.pdf", external_visible=1)

    def test_documents_to_release_name_their_part_and_who_checked_in(self):
        self._link_drawing()
        row, = self.api.get_documents_to_release()
        self.assertEqual((row["part"], row["checked_in_by"]), ("P1 rev B", "Asha Rao"))

    def test_release_screen_describes_the_current_version(self):
        self._link_drawing()
        found = self.api.get_release_document("ready")
        self.assertEqual(
            (found["file_name"], found["size_bytes"], found["checked_in_by"], found["part"]),
            ("b.pdf", 214, "Asha Rao", "P1 rev B"))

    def test_release_screen_needs_read_permission_on_the_document(self):
        self.frappe.denied.add(("PLM Document", "read"))
        with self.assertRaises(self.frappe.PermissionError):
            self.api.get_release_document("ready")

    def test_share_preview_lists_only_released_documents_visible_to_suppliers(self):
        self._link_drawing()
        self.assertEqual(self.api.get_share_preview("P1-B")["documents"], [])
        self.frappe.tables["PLM Document"][0]["state"] = "Released"
        preview = self.api.get_share_preview("P1-B")
        self.assertEqual([d["file_name"] for d in preview["documents"]], ["b.pdf"])

    def test_share_preview_refuses_a_revision_that_is_not_released(self):
        with self.assertRaises(self.frappe.ValidationError):
            self.api.get_share_preview("P1-A")

    def test_lists_suppliers_left_on_a_replaced_revision(self):
        rows = self.api.get_outdated_shares()
        self.assertEqual([(r["user"], r["current_revision"]) for r in rows], [("s@example.com", "P1-B")])

    def test_leaves_out_suppliers_who_are_disabled_or_lost_the_role(self):
        self.frappe.tables["User"][0]["enabled"] = 0
        self.assertEqual(self.api.get_outdated_shares(), [])
        self.frappe.tables["User"][0]["enabled"] = 1
        self.frappe.tables["Has Role"] = []
        self.assertEqual(self.api.get_outdated_shares(), [])
        self.assertEqual(len(self.api.get_shares()), 1)

    def test_lists_every_share_with_its_part_and_confirmation(self):
        row, = self.api.get_shares()
        self.assertEqual((row["part_number"], row["revision"], row["title"], row["acknowledged"]),
                         ("P1", "A", "Bracket", 1))

    def _statuses(self):
        return {r["item_revision"]: r["status"] for r in self.api.get_shares()}

    def test_a_share_waits_for_confirmation_only_while_the_supplier_has_a_file(self):
        self.frappe.tables["PLM Supplier Share"] = [
            {"name": "s1", "user": "s@example.com", "item_revision": "P1-A", "acknowledged": 0},
            {"name": "s2", "user": "s@example.com", "item_revision": "P1-B", "acknowledged": 0}]
        self.assertEqual(self._statuses(), {"P1-A": "Replaced", "P1-B": "No file yet"})
        self._link_drawing()
        self.frappe.tables["PLM Document"][0]["state"] = "Released"
        self.assertEqual(self._statuses(), {"P1-A": "Replaced", "P1-B": "Not confirmed"})

    def test_a_confirmed_share_stays_confirmed_after_the_part_is_replaced(self):
        self.assertEqual(self._statuses(), {"P1-A": "Confirmed"})

    def test_an_outdated_share_says_whether_the_current_revision_has_a_file(self):
        row, = self.api.get_outdated_shares()
        self.assertFalse(row["has_file"])
        self._link_drawing()
        self.frappe.tables["PLM Document"][0]["state"] = "Released"
        self.frappe.tables["User"].append({"name": "s@example.com", "enabled": 1})
        row, = self.api.get_outdated_shares()
        self.assertTrue(row["has_file"])

    def test_the_preview_says_whether_the_supplier_can_open_a_file(self):
        self._link_drawing()
        drawing = self.frappe.tables["PLM Document"][0]
        drawing["state"] = "Released"
        self.assertTrue(self.api.get_share_preview("P1-B")["has_file"])
        drawing["file"] = "https://elsewhere.example/a.pdf"
        self.assertFalse(self.api.get_share_preview("P1-B")["has_file"])

    def test_suppliers_go_by_name_and_revisions_by_letter(self):
        self.frappe.tables["User"][0]["full_name"] = "Sam Lee"
        row, = self.api.get_outdated_shares()
        self.assertEqual((row["supplier"], row["has"], row["current"]), ("Sam Lee", "A", "B"))
        self.assertEqual(self.api.get_shares()[0]["supplier"], "Sam Lee")

    def test_a_supplier_without_a_name_goes_by_address(self):
        self.assertEqual(self.api.get_shares()[0]["supplier"], "s@example.com")

    def test_shares_a_released_revision_through_the_record_so_its_checks_run(self):
        self.assertEqual(self.api.share("P1-B", "s@example.com", "new holes"), {"share": "SHARE-1"})
        self.assertEqual(self.inserted, [
            {"item_revision": "P1-B", "user": "s@example.com", "notes": "new holes"}])

    def test_refuses_to_share_a_revision_that_is_not_released(self):
        with self.assertRaises(self.frappe.ValidationError):
            self.api.share("P1-A", "s@example.com")
        self.assertEqual(self.inserted, [])

    def test_releases_through_the_document_so_its_checks_run(self):
        released = []
        document = Row(name="ready", release=lambda: released.append("ready"))
        self.frappe.get_doc = lambda doctype, name: document
        self.assertEqual(self.api.release("ready"), {"document": "ready"})
        self.assertEqual(released, ["ready"])

    def _draft_part(self):
        self.frappe.tables["PLM Item Revision"].append(
            {"name": "P1-C", "part_number": "P1", "revision": "C", "title": "Bracket",
             "state": "Draft"})
        part = self.frappe.get_doc("PLM Item Revision", "P1-C")
        part.documents = []
        part.append = lambda table, row: part.documents.append(Row(row))
        kept = self.frappe.get_doc
        self.frappe.get_doc = lambda doctype, name: (
            part if name == "P1-C" else kept(doctype, name))
        return part

    def test_offers_only_draft_revisions_to_link(self):
        self._draft_part()
        self.assertEqual([p["value"] for p in self.api.search_draft_parts("P1")], ["P1-C"])

    def test_links_a_document_to_a_draft_revision(self):
        part = self._draft_part()
        self.api.link_document("ready", "P1-C")
        self.assertEqual(part.documents, [{"document": "ready", "usage": "Reference"}])
        self.assertEqual(self.frappe.saved, [("PLM Item Revision", "P1-C")])
        # The role only reads part revisions; this one change is theirs to make.
        self.assertTrue(part.flags.ignore_permissions)
        self.assertIn("ready", self.frappe.comments[0][1])

    def test_refuses_a_link_the_records_do_not_allow(self):
        part = self._draft_part()
        self.frappe.tables["PLM Document"].append({"name": "gone", "state": "Obsolete"})
        for document, revision in (("ready", "P1-B"), ("gone", "P1-C"), ({"a": 1}, "P1-C")):
            with self.assertRaises(self.frappe.ValidationError):
                self.api.link_document(document, revision)
        part.documents = [Row(document="ready")]
        with self.assertRaises(self.frappe.ValidationError):
            self.api.link_document("ready", "P1-C")
        self.assertEqual(self.frappe.saved, [])

    def test_a_link_needs_write_on_the_document_and_read_on_the_part(self):
        self._draft_part()
        for denied in (("PLM Document", "write"), ("PLM Item Revision", "read")):
            self.frappe.denied = {denied}
            with self.assertRaises(self.frappe.PermissionError):
                self.api.link_document("ready", "P1-C")
        self.assertEqual(self.frappe.saved, [])

    def test_outdated_rows_have_a_unique_key(self):
        self.assertEqual([r["row"] for r in self.api.get_outdated_shares()], ["s@example.com P1"])

    def test_other_roles_are_refused(self):
        self.frappe.roles = ["PLM Viewer"]
        for call in (self.api.get_documents_to_release, self.api.get_outdated_shares,
                     self.api.get_shares, lambda: self.api.share("P1-B", "s@example.com"),
                     lambda: self.api.get_release_document("ready"),
                     lambda: self.api.get_share_preview("P1-B"),
                     self.api.search_draft_parts,
                     lambda: self.api.link_document("ready", "P1-B"),
                     lambda: self.api.release("ready")):
            with self.assertRaises(self.frappe.PermissionError):
                call()


if __name__ == "__main__":
    unittest.main()
