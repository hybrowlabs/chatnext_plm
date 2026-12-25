# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""The change-order list every internal role opens inside the app (#463)."""
import json
import re
import unittest
from datetime import date

from chatnext_plm.logic import persona, studio_pages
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
        self.assertIn("item.file", page)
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
        self.frappe.utils.nowdate = lambda: "2026-04-01"

    def test_every_internal_role_gets_the_list(self):
        for role in INTERNAL:
            self.frappe.roles = [role]
            (row,) = self.common.get_changes()
            self.assertEqual(
                (row["requested_by_name"], row["submitted"], row["landed"]),
                ("Asha Rao", "1 Mar", "9 Mar"), role)

    def test_names_are_read_once_for_the_whole_list(self):
        self.frappe.roles = ["PLM Viewer"]
        self.frappe.tables["PLM ECO"].append(dict(self.frappe.tables["PLM ECO"][0], name="E2",
                                                  requested_by="gone@example.com"))
        self.frappe.db.get_value = lambda *args, **kwargs: self.fail("one query per row")
        self.assertEqual([row["requested_by_name"] for row in self.common.get_changes()],
                         ["Asha Rao", "gone@example.com"])

    def test_a_cancelled_change_is_listed_but_stands_on_no_chart(self):
        self.frappe.roles = ["PLM Viewer"]
        self.frappe.tables["PLM ECO"][0]["state"] = "Cancelled"
        (row,) = self.common.get_changes()
        self.assertEqual((row["submitted"], row["starts_on"], row["lands_on"]), ("1 Mar", None, None))

    def test_the_page_shows_them_as_table_gantt_or_calendar_above_the_requests(self):
        (page,) = [json.dumps(p) for p in pages().values() if p["page_name"] == "plm-changes"]
        for part in ("GanttChart", '"Calendar"', "/plm/change/", "Decision or effective"):
            self.assertIn(part, page)
        self.assertLess(page.index("GanttChart"), page.index("Change requests"))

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
        for role in ("PLM ECO Approver", "PLM Quality Manager"):
            menu = persona.navigation([role], ["PLM ECO"])
            self.assertIn("/plm/changes", [i["route"] for i in menu], role)
        for key in ("/approver", "/quality"):
            self.assertNotIn("'/desk/plm-eco'", built[key], key)
        for key in ("/quality", "/review/:name"):
            self.assertNotIn("/desk/plm-eco", built[key], key)

    def test_only_someone_who_can_still_edit_is_offered_the_desk_form(self):
        change = next(p for p in pages().values() if p["route"] == "/change/:name")
        (button,) = desk_buttons(change["blocks"][0])
        self.assertEqual(button["visibilityCondition"], "change.data?.can_submit")


class TestDates(unittest.TestCase):
    def test_the_year_is_shown_only_when_it_is_not_this_one(self):
        today = date(2026, 4, 1)
        self.assertEqual(persona.short_date("2026-03-01 10:00:00", today), "1 Mar")
        self.assertEqual(persona.short_date(date(2025, 12, 24), today), "24 Dec 2025")
        self.assertEqual(persona.short_date(None, today), "")


class TestStateBadges(FrappeTest):
    def test_each_state_has_the_colour_of_the_mock_ups(self):
        colours = dict(re.findall(r"'([^']+)': '(\w+)'", studio_pages.STATE_THEME))
        for theme, states in (("green", ("Released", "Approved")), ("red", ("Rejected",)),
                              ("amber", ("Submitted", "In Review", "In Approval"))):
            for state in states:
                self.assertEqual(colours.get(state), theme, state)
        for state in ("Draft", "Obsolete", "Cancelled"):
            self.assertNotIn(state, colours)
        self.assertIn("|| 'gray'", studio_pages.STATE_THEME)

    def test_every_state_badge_on_every_page_uses_those_colours(self):
        def badges(node):
            if isinstance(node, list):
                for child in node:
                    yield from badges(child)
            elif isinstance(node, dict):
                if node.get("componentName") == "Badge":
                    yield node["componentProps"]
                for child in node.values():
                    yield from badges(child)

        checked = 0
        for name, page in pages().items():
            for props in badges(page["blocks"]):
                bound = re.fullmatch(r"{{ (\S*\bstate) }}", props["label"])
                if not bound and props["label"] != "In Review":
                    continue
                value = bound.group(1) if bound else "'In Review'"
                row = value.split(".")[0] in ("item", "dataItem")
                # The chart's rows carry the colour that the server chose.
                if row and props.get("theme") == "{{ %s.theme }}" % value.split(".")[0]:
                    continue
                with self.subTest(page=name, badge=props["label"]):
                    self.assertEqual(props.get("theme"), studio_pages._state_theme(value))
                    checked += 1
        self.assertGreater(checked, 10)

    def test_the_schedule_uses_the_same_colours(self):
        colours = dict(re.findall(r"'([^']+)': '(\w+)'", studio_pages.STATE_THEME))
        for state, (theme, _) in self.load("api.manager").STATE_COLOURS.items():
            self.assertEqual(theme, colours.get(state, "gray"), state)


if __name__ == "__main__":
    unittest.main()
