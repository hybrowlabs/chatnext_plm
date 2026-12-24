# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Every persona page carries the same navigation, limited to what the user may open."""
import json
import unittest

from chatnext_plm.logic import persona, studio_pages
from tests.fake_frappe import FrappeTest


def pages():
    records = (json.loads(c) for c in studio_pages.files().values())
    return {r["route"].strip("/"): r for r in records if r["doctype"] == "Studio Page"}


def blocks(block):
    yield block
    for child in block.get("children", []):
        yield from blocks(child)


class TestNavigationOnThePages(unittest.TestCase):
    def test_every_page_has_the_menu_and_sign_out(self):
        for key, page in pages().items():
            with self.subTest(page=key):
                found = list(blocks(page["blocks"][0]))
                menu = [b for b in found if b["componentName"] == "Repeater"
                        and "nav.data" in b["componentProps"]["data"]]
                self.assertEqual(len(menu), 1)
                button = menu[0]["children"][0]
                self.assertIn("=== '%s'" % key, button["componentProps"]["variant"])
                self.assertIn("Sign out", [b.get("componentProps", {}).get("label") for b in found])
                self.assertIn("chatnext_plm.api.common.get_navigation",
                              [r["url"] for r in page["resources"]])


class TestNavigationItems(FrappeTest):
    def menu(self, roles, user_type="System User", readable=()):
        self.frappe.roles = roles
        self.frappe.tables["User"] = [{"name": self.frappe.session.user, "user_type": user_type}]
        self.frappe.has_permission = lambda doctype, ptype="read", *a, **k: doctype in readable
        return self.load("api.common").get_navigation()

    def test_lists_own_pages_then_what_the_user_can_read(self):
        items = self.menu(["PLM Approver", "PLM Engineer"],
                          readable=("PLM Item Revision", "PLM ECO"))
        self.assertEqual([(i["label"], i["route"]) for i in items],
                         [("Approvals", "/plm/approver"), ("Design", "/plm/engineer"),
                          ("Parts", "/desk/plm-item-revision"), ("Changes", "/desk/plm-eco")])
        self.assertEqual([i["key"] for i in items[:2]], ["approver", "engineer"])

    def test_portal_users_get_no_desk_links(self):
        items = self.menu(["PLM Supplier"], "Website User", readable=("PLM Item Revision",))
        self.assertEqual([i["route"] for i in items], ["/plm/supplier"])

    def test_every_persona_has_a_menu_label(self):
        for who in persona.PERSONAS:
            self.assertEqual(self.menu([who.role])[0]["route"], persona.page_route(who))
