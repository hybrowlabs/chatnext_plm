# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Every persona page carries the same navigation, limited to what the user may open."""
import json
import subprocess
import unittest

from chatnext_plm.logic import persona, studio_pages
from tests.fake_frappe import FrappeTest


def pages():
    records = (json.loads(c) for path, c in studio_pages.files().items() if path.endswith(".json"))
    return {r["route"].split("/")[1]: r for r in records if r["doctype"] == "Studio Page"}


def blocks(block):
    yield block
    slots = [s for slot in block.get("componentSlots", {}).values() for s in slot["slotContent"]]
    for child in block.get("children", []) + slots:
        yield from blocks(child)


def named(block, name):
    return [b for b in blocks(block) if b["componentName"] == name]


def marked(block):
    """The key of the menu entry a page marks."""
    active, = {i["componentProps"]["active"] for i in named(block, "SidebarItem")
               if "dataItem" in str(i["componentProps"].get("active"))}
    return active.split("'")[1]


def click(block):
    return block["componentEvents"]["click"]["script"]


class TestNavigationOnThePages(unittest.TestCase):
    def test_the_side_bar_has_room_for_whole_letters(self):
        for key, page in pages().items():
            with self.subTest(page=key):
                bar, = named(page["blocks"][0], "Sidebar")
                self.assertEqual(bar["classes"], ["[&_.truncate]:!leading-snug"])

    def test_every_page_has_the_menu_and_sign_out(self):
        for key, page in pages().items():
            with self.subTest(page=key):
                found = list(blocks(page["blocks"][0]))
                menu = [b for b in found if b["componentName"] == "Repeater"
                        and "nav.data" in b["componentProps"]["data"]
                        # the list pages also have a row for the phone's Library tab
                        and "'library'" not in b["componentProps"]["data"]]
                self.assertEqual(len(menu), 2)  # the side bar, and the tabs on phones
                item, = named(menu[0], "SidebarItem")
                # A record's screen marks the list it belongs to, like its breadcrumb.
                current = {k: "plm-item-revision" for k in ("parts", "part", "new-part", "edit-part",
                                                            "bom", "compare", "add-document")}
                current.update({k: "plm-eco" for k in ("changes", "change", "new-change", "request", "first-change")})
                current.update({k: "plm-document" for k in ("documents", "document")})
                # A task reached from a persona's home keeps that persona marked.
                current.update({"release": "manager", "review": "approver",
                                "document-release": "doccontrol", "share": "doccontrol",
                                "impact": "planner", "sync-log": "admin", "setup": "admin",
                                "shared-part": "supplier"})
                current = current.get(key, key)
                self.assertEqual(item["componentProps"]["active"],
                                 "{{ dataItem.key === '%s' }}" % current)
                self.assertIn("chatnext_plm.api.common.get_navigation",
                              [r["url"] for r in page["resources"]])


    def test_every_page_marks_an_entry_of_the_menu(self):
        roles = [p.role for p in persona.PERSONAS]
        keys = {i["key"] for i in persona.navigation(roles, [d for _, d in persona.NAV_LISTS])}
        for key, page in pages().items():
            self.assertIn(marked(page["blocks"][0]), keys | {"notifications"}, key)

    def test_a_record_page_starts_its_breadcrumb_at_the_marked_list(self):
        first = {"plm-item-revision": "/parts", "plm-eco": "/changes", "plm-document": "/documents"}
        for key, page in pages().items():
            block = page["blocks"][0]
            route = first.get(marked(block))
            if key == "new-change":
                route = "/parts"  # it is raised from a part, and the way back leads there
            for crumbs in named(block, "Breadcrumbs") if route else ():
                self.assertEqual(crumbs["componentProps"]["items"].split("route: ")[1].split(" ")[0],
                                 "'%s'" % route, key)

    def test_the_review_page_leads_back_to_the_readers_own_home(self):
        crumbs, = named(pages()["review"]["blocks"][0], "Breadcrumbs")
        items = crumbs["componentProps"]["items"].strip("{} ")
        cases = {("PLM Approver",): "/approver", ("PLM Quality Manager",): "/quality",
                 ("PLM Approver", "PLM Quality Manager"): "/approver",
                 ("PLM Manager", "PLM Quality Manager"): "/quality", (): "/approver"}
        for roles, home in cases.items():
            nav = {"data": persona.navigation(roles, [])}
            script = ("const nav = %s, route = { params: { name: 'ECO-1' }, path: '/review/ECO-1' };"
                      "console.log((%s)[0].route)" % (json.dumps(nav), items))
            shown = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
            self.assertEqual(shown.stdout.strip(), home, roles)

    def test_only_the_lists_show_the_phone_row_of_lists(self):
        shown = {key for key, page in pages().items()
                 if any(b.get("blockName") == "library" for b in blocks(page["blocks"][0]))}
        self.assertEqual(shown, {"parts", "changes", "documents"})


class TestSidebar(unittest.TestCase):
    """The menu is Studio's Sidebar; on phones it is a bar of tabs at the bottom."""

    def setUp(self):
        self.pages = pages()

    def parts(self, key):
        root = self.pages[key]["blocks"][0]
        bar, phone, main, _ = root["children"]
        return root, bar, phone, main

    def test_the_bar_is_built_from_the_sidebar_components(self):
        for key, page in self.pages.items():
            with self.subTest(page=key):
                root, bar, _, main = self.parts(key)
                self.assertEqual(root["baseStyles"]["flexDirection"], "row")
                self.assertEqual(bar["componentName"], "Sidebar")
                self.assertEqual(bar["mobileStyles"]["display"], "none")
                header, = named(bar, "SidebarHeader")
                self.assertEqual(header["componentProps"]["title"], "Chatnext PLM")
                self.assertEqual(header["componentProps"]["subtitle"],
                                 "{{ whoami.data?.full_name || '' }}")
                self.assertIn("chatnext_plm.api.common.get_user_name",
                              [r["url"] for r in page["resources"]])
                label, = named(bar, "SidebarLabel")
                self.assertEqual(label["visibilityCondition"], "dataItem.heading")
                self.assertEqual(label["baseStyles"]["marginTop"], "12px")
                self.assertFalse(named(bar, "Button"))
                if key not in ("parts", "changes", "documents"):  # they have the library row
                    self.assertFalse([b for b in named(main, "Repeater")
                                      if "nav.data" in b["componentProps"]["data"]])

    def test_the_header_has_a_near_black_mark_and_a_menu(self):
        for key in self.pages:
            with self.subTest(page=key):
                header, = named(self.parts(key)[1], "SidebarHeader")
                mark, = header["componentSlots"]["prefix"]["slotContent"]
                self.assertEqual(mark["baseStyles"]["backgroundColor"], "var(--surface-gray-10)")
                # The component draws its chevron only when it has a menu to open.
                menu = header["componentProps"]["menuItems"]
                self.assertIn("label: 'Sign out'", menu)
                self.assertIn("call('logout')", menu)

    def test_the_menu_and_the_tabs_show_what_waits(self):
        for key, page in self.pages.items():
            with self.subTest(page=key):
                _, bar, phone, _ = self.parts(key)
                self.assertIn("chatnext_plm.api.counts.get_counts",
                              [r["url"] for r in page["resources"]])
                repeater, = named(bar, "Repeater")
                item, = named(repeater, "SidebarItem")
                self.assertIn("counts.data?.[dataItem.key]", item["componentProps"]["suffix"])
                badge = [t for t in named(phone, "TextBlock") if "counts" in json.dumps(t)]
                self.assertEqual([b["visibilityCondition"] for b in badge],
                                 ["counts.data?.[dataItem.key]"])

    def test_search_opens_the_parts_page_of_the_callers_menu(self):
        search, = [i for i in named(self.parts("schedule")[1], "SidebarItem")
                   if i["componentProps"]["label"] == "Search"]
        parts = "nav.data?.find((i) => i.key === 'plm-item-revision')"
        self.assertEqual(click(search), "window.location.assign(%s.route)" % parts)
        self.assertTrue(search["visibilityCondition"].startswith(parts))

    def test_the_page_title_is_in_a_header_element(self):
        for key in self.pages:
            with self.subTest(page=key):
                header = self.parts(key)[-1]["children"][0]
                self.assertEqual((header["componentName"], header["originalElement"]),
                                 ("header", "header"))
                self.assertEqual(header["baseStyles"]["minHeight"], "48px")

    def test_sign_out_and_collapse_are_at_the_foot(self):
        for key in self.pages:
            with self.subTest(page=key):
                _, bar, _, main = self.parts(key)
                foot = bar["children"][-1]
                self.assertEqual(foot["baseStyles"]["marginTop"], "auto")
                sign_out, toggle = foot["children"]
                self.assertEqual(sign_out["componentProps"]["label"], "Sign out")
                self.assertIn("call('logout')", click(sign_out))
                self.assertEqual(toggle["componentName"], "SidebarCollapseToggle")
                # The side bar is off on phones, so the account menu signs out there.
                account, = [b for b in blocks(main) if b.get("blockName") == "account"]
                self.assertIn("Sign out", [b["componentProps"]["label"]
                                           for b in named(account, "Button")])

    def test_on_phones_it_is_a_bottom_bar_that_covers_nothing(self):
        for key, page in self.pages.items():
            with self.subTest(page=key):
                root, _, phone, main = self.parts(key)
                self.assertEqual(root["mobileStyles"]["flexDirection"], "column")
                self.assertEqual(phone["baseStyles"]["display"], "none")
                self.assertEqual((phone["mobileStyles"]["display"], phone["mobileStyles"]["position"],
                                  phone["mobileStyles"]["bottom"]), ("flex", "fixed", "0px"))
                tab, = named(phone, "Button")
                self.assertEqual(click(tab), "window.location.assign(dataItem.route)")
                self.assertEqual(tab["baseStyles"]["flexDirection"], "column")
                self.assertNotIn("paddingBottom", main.get("mobileStyles", {}))
                room = root["children"][-1]
                self.assertEqual(room["mobileStyles"]["display"], "flex")
                self.assertEqual(room["baseStyles"]["display"], "none")
                self.assertEqual(room["baseStyles"]["height"], phone["mobileStyles"]["height"])
                # No tabs, no empty strip (#627).
                self.assertEqual(room["visibilityCondition"], phone["visibilityCondition"])


def side(items):
    """What the side bar lists; the phone's Library tab is not one of them."""
    return [i for i in items if not i.get("tab_only")]


class TestNavigationItems(FrappeTest):
    def menu(self, roles, user_type="System User", readable=()):
        self.frappe.roles = roles
        self.frappe.tables["User"] = [{"name": self.frappe.session.user, "user_type": user_type}]
        self.frappe.has_permission = lambda doctype, ptype="read", *a, **k: doctype in readable
        return self.load("api.common").get_navigation()

    def test_lists_own_pages_then_what_the_user_can_read(self):
        items = side(self.menu(["PLM Approver", "PLM Engineer"],
                               readable=("PLM Item Revision", "PLM ECO")))
        self.assertEqual([(i["label"], i["route"]) for i in items],
                         [("Approvals", "/plm/approver"), ("Decided", "/plm/decided"),
                          ("Design", "/plm/engineer"),
                          ("Parts", "/plm/parts"), ("Changes", "/plm/changes")])
        self.assertEqual([i["key"] for i in items[:3]], ["approver", "decided", "engineer"])

    def test_parts_is_the_app_page_for_every_role_that_reads_parts(self):
        for role in ("PLM Engineer", "PLM Approver", "PLM Quality Manager", "PLM Planner",
                     "PLM Document Controller", "PLM Viewer", "PLM Manager",
                     "PLM Administrator", "System Manager"):
            items = self.menu([role], readable=("PLM Item Revision",))
            self.assertEqual([i["route"] for i in items if i["label"] == "Parts"],
                             ["/plm/parts"], role)

    def test_parts_is_the_desk_list_for_a_role_the_parts_page_refuses(self):
        items = self.menu(["PLM Sync"], readable=("PLM Item Revision",))
        self.assertEqual([i["route"] for i in items if i["label"] == "Parts"],
                         ["/desk/plm-item-revision"])

    def test_portal_users_get_no_desk_links(self):
        items = self.menu(["PLM Supplier"], "Website User", readable=("PLM Item Revision",))
        self.assertEqual([i["route"] for i in items], ["/plm/supplier"])

    def test_every_item_has_an_icon(self):
        items = self.menu([p.role for p in persona.PERSONAS],
                          readable=[doctype for _, doctype in persona.NAV_LISTS])
        shared = {key for links in persona.NAV_PAGES.values() for key, _ in links}
        own = len(persona.PERSONAS) + len(shared)
        self.assertEqual(len(side(items)), own + len(persona.NAV_LISTS))
        for item in items:
            self.assertTrue(item["icon"].startswith("lucide-"), item)

    def test_sections_are_headed_by_the_role_and_the_library(self):
        items = side(self.menu(["PLM Document Controller"],
                               readable=("PLM Item Revision", "PLM BOM")))
        self.assertEqual([i.get("heading") for i in items],
                         ["Document controller", None, None, "Library", None])

    def test_several_roles_share_a_neutral_heading(self):
        items = self.menu(["PLM Approver", "PLM Engineer"])
        self.assertEqual([i.get("heading") for i in items], ["My pages", None, None])

    def test_a_role_links_its_own_pages_under_its_home(self):
        items = self.menu(["PLM Manager"])
        self.assertEqual([(i["label"], i["route"]) for i in items],
                         [("Today", "/plm/manager"), ("Stuck", "/plm/stuck"),
                          ("Schedule", "/plm/schedule"), ("Sync", "/plm/sync")])

    def test_both_reviewing_roles_link_their_decisions_once(self):
        for roles in (["PLM Approver"], ["PLM Quality Manager"],
                      ["PLM Approver", "PLM Quality Manager"]):
            routes = [i["route"] for i in self.menu(roles)]
            self.assertEqual(routes.count("/plm/decided"), 1, roles)
        self.assertNotIn("/plm/decided", [i["route"] for i in self.menu(["PLM Engineer"])])

    def test_every_role_page_link_has_a_page(self):
        built = {page["route"] for page in pages().values()}
        for links in persona.NAV_PAGES.values():
            for key, _ in links:
                self.assertIn("/" + key, built)

    def test_homes_keep_the_role_names_when_there_are_several(self):
        labels = [i["label"] for i in self.menu(["PLM Approver", "PLM Engineer"])]
        self.assertEqual(labels, ["Approvals", "Decided", "Design"])
        self.assertEqual(self.menu(["PLM Engineer"])[0]["label"], "My work")
        self.assertEqual(self.menu(["PLM Quality Manager"])[0]["label"], "To review")

    def test_who_installed_the_app_reaches_the_administrators_page(self):
        self.assertEqual([i["route"] for i in side(self.menu(["System Manager"]))], ["/plm/admin"])
        self.assertEqual([i["route"] for i in side(self.menu(["System Manager", "PLM Engineer"]))],
                         ["/plm/engineer"])

    def test_the_header_names_the_signed_in_user(self):
        self.frappe.tables["User"] = [{"name": self.frappe.session.user, "full_name": "L. Dias"}]
        self.assertEqual(self.load("api.common").get_user_name(), {"full_name": "L. Dias"})

    def test_every_persona_has_a_menu_label(self):
        for who in persona.PERSONAS:
            self.assertEqual(self.menu([who.role])[0]["route"], persona.page_route(who))
