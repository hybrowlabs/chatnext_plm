# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""The change-order list every internal role opens inside the app (#463)."""
import json
import unittest

from chatnext_plm.logic import persona
from tests.fake_frappe import FrappeTest
from tests.test_studio_app import pages

INTERNAL = [p.role for p in persona.PERSONAS if p.key != "supplier"]


def desk_buttons(node):
    if node.get("componentProps", {}).get("label") == "Open in desk":
        yield node
    for child in node.get("children") or []:
        yield from desk_buttons(child)


class TestDocumentList(FrappeTest):
    def setUp(self):
        super().setUp()
        row = {"name": "DOC-1", "title": "Bracket drawing", "version": 2, "state": "Draft",
               "checked_out_by": "eng@example.com", "file": "/private/files/bracket.pdf"}
        self.frappe.tables.update({
            "PLM Document": [row, dict(row, name="DOC-2", checked_out_by=None, file=None)],
            "User": [{"name": "eng@example.com", "full_name": "Asha Rao"}]})
        self.common = self.load("api.common")

    def test_every_internal_role_gets_the_list_with_who_holds_each(self):
        for role in INTERNAL:
            self.frappe.roles = [role]
            rows = self.common.get_library_documents()
            self.assertEqual([r["held_by"] for r in rows], ["Asha Rao", "Nobody"], role)

    def test_only_those_who_check_in_get_the_document_page(self):
        for role, offered in (("PLM Engineer", True), ("PLM Manager", True),
                              ("PLM Viewer", False), ("PLM Planner", False)):
            self.frappe.roles = [role]
            self.assertEqual(self.common.get_library_documents()[0]["can_open"], offered, role)

    def test_others_who_may_edit_a_document_keep_its_desk_form(self):
        for role in ("PLM Document Controller", "PLM Quality Manager"):
            self.frappe.roles = [role]
            row = self.common.get_library_documents()[0]
            self.assertEqual((row["can_open"], row["can_edit_on_desk"]), (False, True), role)
        self.frappe.denied.add(("PLM Document", "write"))
        self.assertFalse(self.common.get_library_documents()[0]["can_edit_on_desk"])
        self.frappe.roles = ["PLM Engineer"]
        self.frappe.denied.clear()
        self.assertFalse(self.common.get_library_documents()[0]["can_edit_on_desk"])
        (page,) = [json.dumps(p) for p in pages().values() if p["page_name"] == "plm-documents"]
        self.assertIn("/desk/plm-document/", page)

    def test_a_role_without_read_access_gets_an_empty_list(self):
        self.frappe.roles = ["PLM Viewer"]
        self.frappe.denied.add(("PLM Document", "read"))
        self.assertEqual(self.common.get_library_documents(), [])

    def test_a_supplier_is_refused(self):
        self.frappe.roles = ["PLM Supplier"]
        with self.assertRaises(self.frappe.PermissionError):
            self.common.get_library_documents()

    def test_the_page_lists_them_with_the_file_and_the_side_bar_opens_it(self):
        (page,) = [json.dumps(p) for p in pages().values() if p["page_name"] == "plm-documents"]
        self.assertIn("common.get_library_documents", page)
        self.assertIn("dataItem.file", page)
        items = persona.navigation(["PLM Viewer"], ["PLM Document"])
        self.assertEqual(items[-1]["route"], "/plm/documents")


class TestRequestList(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.tables.update({
            "PLM ECR": [{"name": "R1", "title": "Cracked bracket", "state": "Submitted",
                         "severity": "High", "linked_eco": None, "owner": "eng@example.com"}],
            "User": [{"name": "eng@example.com", "full_name": "Asha Rao"}]})
        self.common = self.load("api.common")

    def test_a_reader_of_requests_gets_them_with_who_raised_each(self):
        self.frappe.roles = ["PLM Engineer"]
        (row,) = self.common.get_requests()
        self.assertEqual((row["name"], row["raised_by"]), ("R1", "Asha Rao"))

    def test_a_role_without_read_access_gets_an_empty_list_not_an_error(self):
        self.frappe.roles = ["PLM Viewer"]
        self.frappe.denied.add(("PLM ECR", "read"))
        self.assertEqual(self.common.get_requests(), [])

    def test_a_supplier_is_refused(self):
        self.frappe.roles = ["PLM Supplier"]
        with self.assertRaises(self.frappe.PermissionError):
            self.common.get_requests()

    def test_the_changes_page_lists_them_and_opens_one(self):
        (page,) = [json.dumps(p) for p in pages().values() if p["page_name"] == "plm-changes"]
        self.assertIn("common.get_requests", page)
        self.assertIn("/plm/request/", page)


class TestChangeList(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.tables.update({
            "PLM ECO": [{"name": "E1", "title": "Thicker plate", "state": "In Approval",
                         "owner": "eng@example.com", "requested_by": None,
                         "submitted_on": "2026-03-01 10:00:00", "effective_date": "2026-03-09",
                         "released_on": None, "affected_items": [], "impact_summary": "3 orders"}],
            "PLM ECO Approval": [],
            "User": [{"name": "eng@example.com", "full_name": "Asha Rao"}]})
        self.common = self.load("api.common")

    def test_every_internal_role_gets_the_list(self):
        for role in INTERNAL:
            self.frappe.roles = [role]
            (row,) = self.common.get_changes()
            self.assertEqual(
                (row["raised_by"], row["submitted"], row["due"]),
                ("Asha Rao", "2026-03-01", "2026-03-09"), role)

    def test_names_are_read_once_for_the_whole_list(self):
        self.frappe.roles = ["PLM Viewer"]
        self.frappe.tables["PLM ECO"].append(dict(self.frappe.tables["PLM ECO"][0], name="E2",
                                                  requested_by="gone@example.com"))
        self.frappe.db.get_value = lambda *args, **kwargs: self.fail("one query per row")
        self.assertEqual([row["raised_by"] for row in self.common.get_changes()],
                         ["Asha Rao", "gone@example.com"])

    def test_a_supplier_does_not(self):
        self.frappe.roles = ["PLM Supplier"]
        with self.assertRaises(self.frappe.PermissionError):
            self.common.get_changes()

    def test_a_reader_opens_a_change_but_cannot_submit_it(self):
        self.frappe.tables["PLM ECO"][0]["state"] = "Draft"
        engineer = self.load("api.engineer")
        self.frappe.hidden_fields.add(("PLM ECO", "impact_summary"))
        self.frappe.roles = ["PLM Viewer"]
        change = engineer.get_change("E1")
        self.assertIsNone(change["eco"]["impact_summary"])
        self.assertFalse(change["can_submit"])

    def test_the_menu_and_the_review_roles_stay_in_the_app(self):
        route = dict((i["label"], i["route"]) for i in persona.navigation([], ["PLM ECO"]))
        self.assertEqual(route["Changes"], "/plm/changes")
        built = {p["route"]: json.dumps(p) for p in pages().values()}
        self.assertIn("/plm/change/", built["/changes"])
        for key in ("/approver", "/quality"):
            self.assertIn("/plm/changes", built[key], key)
            self.assertNotIn("'/desk/plm-eco'", built[key], key)
        for key in ("/quality", "/review/:name"):
            self.assertNotIn("/desk/plm-eco", built[key], key)

    def test_only_someone_who_can_still_edit_is_offered_the_desk_form(self):
        change = next(p for p in pages().values() if p["route"] == "/change/:name")
        (button,) = desk_buttons(change["blocks"][0])
        self.assertEqual(button["visibilityCondition"], "change.data?.can_submit")


if __name__ == "__main__":
    unittest.main()
