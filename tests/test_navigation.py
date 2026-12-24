# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Every persona page carries the same navigation, limited to what the user may open."""
import json
import unittest

from chatnext_plm.logic import persona, studio_pages
from tests.fake_frappe import FrappeTest


def pages():
    records = (json.loads(c) for path, c in studio_pages.files().items() if path.endswith(".json"))
    return {r["route"].split("/")[1]: r for r in records if r["doctype"] == "Studio Page"}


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
                button = menu[0]["children"][0]["children"][1]
                # A screen reached from a persona's home keeps that persona marked.
                current = {k: "manager" for k in ("release", "stuck", "schedule", "sync")}
                current["review"] = "approver"
                current.update({"change": "engineer", "new-change": "engineer", "parts": "plm-item-revision",
                                "new-part": "engineer", "bom": "engineer", "document": "engineer",
                                "edit-part": "engineer", "add-document": "engineer", "changes": "plm-eco",
                                "documents": "plm-document", "sync-log": "admin"})
                current = current.get(key, key)
                self.assertIn("=== '%s'" % current, button["componentProps"]["variant"])
                self.assertIn("Sign out", [b.get("componentProps", {}).get("label") for b in found])
                self.assertIn("Chatnext PLM", [b.get("componentProps", {}).get("text") for b in found])
                self.assertIn("chatnext_plm.api.common.get_navigation",
                              [r["url"] for r in page["resources"]])


class TestSidebar(unittest.TestCase):
    """The menu is a side bar that collapses to icons; on phones it is a bottom bar."""

    def setUp(self):
        self.pages = pages()

    def parts(self, key):
        root = self.pages[key]["blocks"][0]
        bar, main = root["children"]
        return root, bar, main

    def test_the_bar_sits_beside_the_page_and_holds_the_menu(self):
        for key in self.pages:
            with self.subTest(page=key):
                root, bar, main = self.parts(key)
                self.assertEqual(root["baseStyles"]["flexDirection"], "row")
                self.assertEqual(root["mobileStyles"]["flexDirection"], "column")
                self.assertTrue(any(b["componentName"] == "Repeater" for b in blocks(bar)))
                self.assertNotIn("nav.data", json.dumps(main))
                self.assertIn("Sign out", json.dumps(main))

    def test_it_collapses_to_icons(self):
        for key, page in self.pages.items():
            with self.subTest(page=key):
                _, bar, _ = self.parts(key)
                self.assertIn(("mini", '""'), [(v["variable_name"], v["initial_value"])
                                               for v in page["variables"]])
                # A fixed column for labels, or as narrow as the icons.
                self.assertEqual(bar["baseStyles"]["width"], "{{ mini ? 'auto' : '220px' }}")
                buttons = [b for b in blocks(bar) if b["componentName"] == "Button"]
                item, toggle = buttons
                self.assertEqual(item["componentProps"]["icon"], "{{ mini ? dataItem.icon : '' }}")
                self.assertEqual(item["componentProps"]["iconLeft"], "{{ mini ? '' : dataItem.icon }}")
                self.assertEqual(item["componentProps"]["label"], "{{ dataItem.label }}")
                self.assertEqual(toggle["componentEvents"]["click"]["script"],
                                 "mini.value = mini.value ? '' : '1'")

    def test_on_phones_it_is_a_bottom_bar_that_covers_nothing(self):
        for key in self.pages:
            with self.subTest(page=key):
                _, bar, main = self.parts(key)
                self.assertEqual((bar["mobileStyles"]["position"], bar["mobileStyles"]["bottom"]),
                                 ("fixed", "0px"))
                self.assertEqual(bar["mobileStyles"]["width"], "100%")
                toggle = [b for b in blocks(bar) if b["componentName"] == "Button"][1]
                self.assertEqual(toggle["mobileStyles"]["display"], "none")
                self.assertIn("paddingBottom", main["mobileStyles"])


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
                          ("Parts", "/plm/parts"), ("Changes", "/plm/changes")])
        self.assertEqual([i["key"] for i in items[:2]], ["approver", "engineer"])

    def test_parts_is_the_desk_list_for_roles_the_parts_page_refuses(self):
        for role, route in (("PLM Manager", "/plm/parts"), ("System Manager", "/plm/parts"),
                            ("PLM Planner", "/desk/plm-item-revision"),
                            ("PLM Viewer", "/desk/plm-item-revision")):
            items = self.menu([role], readable=("PLM Item Revision",))
            self.assertEqual([i["route"] for i in items if i["label"] == "Parts"], [route], role)

    def test_portal_users_get_no_desk_links(self):
        items = self.menu(["PLM Supplier"], "Website User", readable=("PLM Item Revision",))
        self.assertEqual([i["route"] for i in items], ["/plm/supplier"])

    def test_every_item_has_an_icon(self):
        items = self.menu([p.role for p in persona.PERSONAS],
                          readable=[doctype for _, doctype in persona.NAV_LISTS])
        self.assertEqual(len(items), len(persona.PERSONAS) + len(persona.NAV_LISTS))
        for item in items:
            self.assertTrue(item["icon"].startswith("lucide-"), item)

    def test_every_persona_has_a_menu_label(self):
        for who in persona.PERSONAS:
            self.assertEqual(self.menu([who.role])[0]["route"], persona.page_route(who))
