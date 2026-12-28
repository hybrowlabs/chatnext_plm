# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The Notifications page: the caller's own messages about PLM records (#505)."""
import unittest

from chatnext_plm.logic import notify, persona
from tests.fake_frappe import NOW, FrappeTest
from tests.test_navigation import blocks, named, pages

ME = "me@example.com"


def message(name, doctype="PLM ECO", record="ECO-1", user=ME, read=0, subject="Something"):
    return {"name": name, "for_user": user, "document_type": doctype, "document_name": record,
            "read": read, "subject": subject, "creation": NOW}


class TestNotifications(FrappeTest):
    def test_only_the_callers_messages_about_plm_records(self):
        self.frappe.roles = ["PLM Engineer"]
        self.frappe.tables["Notification Log"] = [
            message("N1", subject="<b>ECO-1</b> is &lt;now&gt; Released"), message("N2", user="other"),
            message("N3", doctype="Sales Order"), message("N4", read=1)]
        rows = self.load("api.common").get_notifications()
        self.assertEqual([(r["name"], r["unread"]) for r in rows], [("N1", True), ("N4", False)])
        self.assertEqual(rows[0]["text"], "ECO-1 is <now> Released")
        self.assertEqual((rows[0]["route"], rows[0]["when"]), ("/plm/change/ECO-1", "20 Jan, 00:00"))

    def test_a_bom_opens_its_parts_page(self):
        self.frappe.roles = ["PLM Engineer"]
        self.frappe.tables.update({
            "PLM BOM": [{"name": "B1", "item_revision": "P-1-A"}],
            "Notification Log": [message("N1", "PLM BOM", "B1"), message("N2", "PLM BOM", "gone")]})
        routes = [r["route"] for r in self.load("api.common").get_notifications()]
        self.assertEqual(routes, ["/plm/part/P-1-A", None])

    def test_marking_leaves_other_peoples_messages_alone(self):
        rows = [message("N1"), message("N2"), message("N3", user="other")]
        self.frappe.tables["Notification Log"] = rows
        common = self.load("api.common")
        common.mark_notifications_read("N3")
        self.assertEqual([r["read"] for r in rows], [0, 0, 0])
        common.mark_notifications_read("N1")
        self.assertEqual([r["read"] for r in rows], [1, 0, 0])
        common.mark_notifications_read()
        self.assertEqual([r["read"] for r in rows], [1, 1, 0])

    def test_a_filter_is_not_a_name(self):
        for value in (["!=", ""], ""):
            with self.assertRaises(self.frappe.ValidationError):
                self.load("api.common").mark_notifications_read(value)

    def test_the_menu_counts_the_unread_ones(self):
        self.frappe.tables["Notification Log"] = [
            message("N1"), message("N2", read=1), message("N3", user="other")]
        self.assertEqual(self.load("api.counts").get_counts(), {"notifications": 1})

    def test_what_is_mailed_is_listed(self):
        self.frappe.sendmail = lambda **mail: None
        self.load("chatnext_plm.notifications")._send(
            recipients=["a"], cc=["b"], subject="A < B", message="", reference_doctype="PLM ECO",
            reference_name="ECO-1")
        (users, listed), = self.listed
        self.assertEqual(users, ["a", "b"])
        self.assertEqual((listed["subject"], listed["document_name"]), ("A &lt; B", "ECO-1"))
        self.assertEqual(notify.plain(listed["subject"]), "A < B")
        # Frappe mails its other types itself, which would be a second mail.
        self.assertEqual(listed["type"], "Alert")


class TestRecordRoute(unittest.TestCase):
    def check(self, role, expected, *record):
        self.assertEqual(persona.record_route([role], *record), expected, (role, record))

    def test_a_change_opens_where_the_role_acts_on_it(self):
        self.check("PLM Approver", "/plm/review/E", "PLM ECO", "E", "In Approval")
        self.check("PLM Approver", "/plm/change/E", "PLM ECO", "E", "Released")
        self.check("PLM Manager", "/plm/release/E", "PLM ECO", "E", "Approved")
        self.check("PLM Engineer", "/plm/change/E", "PLM ECO", "E", "Approved")
        self.check("PLM Planner", "/plm/impact/E", "PLM ECO", "E", "Approved")
        self.check("PLM Planner", "/plm/change/E", "PLM ECO", "E", "Released")

    def test_other_records(self):
        self.check("PLM Quality Manager", "/plm/request/R", "PLM ECR", "R")
        self.check("PLM Engineer", "/plm/part/P%2F1", "PLM Item Revision", "P/1")
        self.check("PLM Engineer", "/plm/document/D", "PLM Document", "D")
        self.check("PLM Document Controller", "/plm/document-release/D", "PLM Document", "D")
        self.check("PLM Document Controller", "/plm/doccontrol", "PLM Document", None)
        self.check("PLM Document Controller", "/plm/shares", "PLM Supplier Share", "S")

    def test_a_message_about_several_failed_syncs_opens_their_list(self):
        self.check("PLM Manager", "/plm/sync", "PLM Sync Log", None)
        self.check("PLM Administrator", "/plm/sync", "PLM Sync Log", None)
        self.check("PLM Engineer", None, "PLM Sync Log", None)  # the mail links each record

    def test_a_message_about_several_due_changes_opens_the_schedule(self):
        self.check("PLM Manager", "/plm/schedule", "PLM ECO", None)
        self.check("PLM Administrator", None, "PLM ECO", None)  # the schedule is for managers

    def test_a_supplier_is_only_sent_to_their_own_page(self):
        self.check("PLM Supplier", "/plm/supplier", "PLM Supplier Share", "S")
        for doctype in ("PLM ECO", "PLM Item Revision", "PLM Document"):
            self.check("PLM Supplier", None, doctype, "X")


class TestPage(unittest.TestCase):
    def setUp(self):
        self.pages = {p["route"]: p["blocks"][0] for p in pages().values()}

    def test_every_page_links_to_it(self):
        for route, page in self.pages.items():
            item = [i for i in named(page, "SidebarItem")
                    if i["componentProps"]["label"] == "Notifications"]
            self.assertEqual(len(item), 1, route)
            self.assertEqual(item[0]["componentProps"]["active"], route == "/notifications")
            self.assertEqual(item[0]["componentProps"]["suffix"],
                             "{{ counts.data?.notifications > 99 ? '99+' : "
                             "String(counts.data?.notifications || '') }}")

    def test_the_phones_account_menu_links_to_it(self):
        links = [b for b in named(self.pages["/parts"], "Button")
                 if "Notifications" in b["componentProps"].get("label", "")]
        self.assertEqual(len(links), 1)
        # Without its own brackets the count's comparison takes in the text before it.
        self.assertIn("' (' + (counts.data?.notifications > 99", links[0]["componentProps"]["label"])

    def test_a_phone_shows_mark_all_as_read_without_a_menu(self):
        page = self.pages["/notifications"]
        self.assertNotIn("more", [b.get("blockName") for b in blocks(page)])
        shown = [b for b in named(page, "Button") if b["componentProps"].get("label") == "Mark all as read"]
        self.assertEqual([b.get("mobileStyles", {}).get("display") for b in shown], ["none", "flex"])

    def test_menu_entries_start_at_the_left(self):
        for route, page in self.pages.items():
            for menu in (b for b in blocks(page) if b.get("blockName") in ("account", "more")):
                entries = [b for b in named(menu["children"][0]["componentSlots"]["default"]["slotContent"][0],
                                            "Button")]
                self.assertEqual({b["baseStyles"].get("justifyContent") for b in entries}, {"flex-start"}, route)

    def test_a_row_is_marked_and_then_opens(self):
        text = str(self.pages["/notifications"])
        self.assertIn("{name: item.name}).finally(() => { if (item.route)", text)


if __name__ == "__main__":
    unittest.main()
