# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""On phones: main action at the foot, the rest in a menu, Sign out in an account menu."""
from chatnext_plm.logic import persona
from tests.fake_frappe import FrappeTest
from tests.test_navigation import blocks, click, named, pages
import unittest


def named_block(root, name):
    found = [b for b in blocks(root) if b.get("blockName") == name]
    return found[0] if found else None


def menu_of(popover):
    return popover["componentSlots"]["default"]["slotContent"][0]


def labels(block):
    return [b["componentProps"]["label"] for b in named(block, "Button")]


class TestPhoneHeader(unittest.TestCase):
    def setUp(self):
        self.pages = pages()

    def main(self, key):
        return self.pages[key]["blocks"][0]["children"][-1]

    def test_the_header_keeps_its_buttons_for_desktop_only(self):
        for key in self.pages:
            with self.subTest(page=key):
                actions = named_block(self.main(key), "actions")
                if actions:
                    self.assertEqual(actions["mobileStyles"]["display"], "none")

    def test_sign_out_is_in_the_account_menu(self):
        for key in self.pages:
            with self.subTest(page=key):
                account = named_block(self.main(key), "account")
                # A Popover ignores styles, so the box around it is what hides.
                self.assertEqual(account["componentName"], "div")
                self.assertEqual(account["baseStyles"]["display"], "none")
                self.assertNotEqual(account["mobileStyles"]["display"], "none")
                popover, = account["children"]
                menu = menu_of(popover)
                messages, sign_out = named(menu, "Button")
                self.assertIn("Notifications", messages["componentProps"]["label"])
                self.assertIn("call('logout')", click(sign_out))

    def test_the_main_action_is_at_the_foot_and_the_rest_in_a_menu(self):
        main = self.main("new-change")
        foot = named_block(main, "foot")
        self.assertEqual(main["children"][-1], foot)
        self.assertEqual((foot["baseStyles"]["display"], foot["baseStyles"]["position"],
                          foot["mobileStyles"]["display"]), ("none", "sticky", "flex"))
        self.assertEqual(labels(foot), ["Submit for approval"])
        self.assertEqual(labels(menu_of(named_block(main, "more")["children"][0])), ["Save as draft"])

    def test_the_reviewer_has_both_decisions_at_the_foot(self):
        main = self.main("review")
        self.assertEqual(labels(named_block(main, "foot")), ["Reject", "Approve"])
        self.assertIsNone(named_block(main, "more"))

    def test_neither_bar_nor_menu_shows_empty(self):
        main = self.main("document")
        foot, more = named_block(main, "foot"), named_block(main, "more")
        self.assertEqual(foot["visibilityCondition"], "(document.data?.can_check_out)")
        self.assertEqual(more["visibilityCondition"], "(document.data?.can_check_in)")

    def test_a_page_without_actions_has_neither(self):
        main = self.main("parts")
        self.assertIsNone(named_block(main, "more"))

    def test_the_list_pages_switch_between_the_library_lists(self):
        for key in ("parts", "changes", "documents"):
            with self.subTest(page=key):
                row = named_block(self.main(key), "library")
                self.assertEqual(row["baseStyles"]["display"], "none")
                self.assertNotEqual(row["mobileStyles"]["display"], "none")
                repeater, = named(row, "Repeater")
                self.assertIn("'library'", repeater["componentProps"]["data"])
                tab, = named(repeater, "Button")
                self.assertEqual(click(tab), "window.location.assign(dataItem.route)")
        self.assertIsNone(named_block(self.main("new-part"), "library"))

    def test_the_library_row_is_absent_without_a_library_tab(self):
        # An engineer has no such tab, and an empty Repeater says "No data".
        self.assertNotIn("library", [i["key"] for i in persona.navigation(["PLM Engineer"], list(persona.APP_LISTS))])
        for key in ("parts", "changes", "documents"):
            row = named_block(self.main(key), "library")
            self.assertEqual(row.get("visibilityCondition"),
                             "nav.data?.some((i) => i.key === 'library')")

    def test_a_tab_centres_its_icon_over_its_label(self):
        tab, = named(self.pages["parts"]["blocks"][0]["children"][1], "Button")
        # On the tab itself it does nothing: Button wraps its children in a span.
        stack, = tab["children"]
        marked, _ = stack["children"]
        self.assertEqual([b["componentName"] for b in marked["children"]], ["Icon", "TextBlock"])
        self.assertEqual(stack["baseStyles"]["alignItems"], "center")
        # That span cuts off what is outside the stack, such as a badge above the icon.
        badge = marked["children"][1]
        room = int(stack["baseStyles"]["padding"].split("px")[0])
        self.assertGreaterEqual(room + int(badge["baseStyles"]["top"][:-2]), 0)

    def test_a_line_separates_the_tabs_from_the_page(self):
        bar = self.pages["parts"]["blocks"][0]["children"][1]
        self.assertEqual(bar["baseStyles"]["borderWidth"], "1px 0px 0px 0px")
        # it would be overridden: the JSON sorts it before borderWidth
        self.assertNotIn("borderTopWidth", bar["baseStyles"])

    def test_a_copy_does_what_the_header_button_does(self):
        def behaviour(button):
            return (button["componentProps"], button["componentEvents"],
                    button.get("visibilityCondition"))

        for key in self.pages:
            with self.subTest(page=key):
                main = self.main(key)
                header = named_block(main, "actions")
                originals = [behaviour(b) for b in named(header, "Button")] if header else []
                for name in ("foot", "more"):
                    copies = named_block(main, name)
                    if name == "more" and copies and "display" not in copies.get("mobileStyles", {}):
                        continue  # a home's menu: the only place these actions are (#567)
                    if name == "more" and copies:
                        copies = menu_of(copies["children"][0])
                    for button in named(copies, "Button") if copies else []:
                        self.assertEqual(button["blockName"], "phone-copy")
                        self.assertIn(behaviour(button), originals)

    def test_no_two_blocks_share_an_id(self):
        for key, page in self.pages.items():
            with self.subTest(page=key):
                ids = [b["componentId"] for b in blocks(page["blocks"][0])]
                self.assertEqual(len(ids), len(set(ids)))


class TestOwnFoot(unittest.TestCase):
    def test_a_page_with_its_own_phone_button_gets_no_second_one(self):
        page = next(p for p in pages().values() if p["page_name"] == "plm-release")
        main = page["blocks"][0]["children"][-1]
        self.assertIsNone(named_block(main, "foot"))
        release = [b for b in named(main, "Button") if b["componentProps"]["label"] == "Release now"]
        self.assertEqual(len(release), 2)  # the header's, and the page's own for phones


class TestHomeHeader(unittest.TestCase):
    """One primary action in a home's header; the rest, if real, in a menu (#567)."""

    def test_a_home_header_holds_at_most_one_button(self):
        for who in persona.PERSONAS:
            page = next(p for p in pages().values() if p["page_name"] == who.home_page)
            header = named_block(page["blocks"][0]["children"][-1], "actions")
            with self.subTest(home=who.key):
                self.assertLessEqual(len(named(header, "Button")), 1)

    def test_other_real_actions_are_in_a_menu_on_every_screen(self):
        page = next(p for p in pages().values() if p["page_name"] == "plm-manager-home")
        more = named_block(page["blocks"][0]["children"][-1], "more")
        self.assertNotIn("display", more.get("mobileStyles", {}))
        self.assertNotEqual(more["baseStyles"].get("display"), "none")
        self.assertEqual(labels(menu_of(more["children"][0])), ["New change"])

    def test_no_home_button_only_repeats_the_side_bar(self):
        linked = ["'/plm/%s'" % key for links in persona.NAV_PAGES.values() for key, _ in links]
        linked += ["'%s'" % route for route, _ in persona.APP_LISTS.values()]
        for who in persona.PERSONAS:
            page = next(p for p in pages().values() if p["page_name"] == who.home_page)
            header = page["blocks"][0]["children"][-1]["children"][0]
            for button in named(header, "Button"):
                script = button.get("componentEvents", {}).get("click", {}).get("script", "")
                for route in linked:
                    with self.subTest(home=who.key, route=route):
                        self.assertNotEqual(script, "window.location.assign(%s)" % route)


class TestPhoneTabs(FrappeTest):
    ALL = ("PLM Item Revision", "PLM BOM", "PLM ECO", "PLM Document")

    def menu(self, roles, readable=ALL):
        self.frappe.roles = roles
        self.frappe.tables["User"] = [{"name": self.frappe.session.user, "user_type": "System User"}]
        self.frappe.has_permission = lambda doctype, ptype="read", *a, **k: doctype in readable
        return self.load("api.common").get_navigation()

    def tabs(self, roles, **kwargs):
        return [i["label"] for i in self.menu(roles, **kwargs) if not i.get("no_tab")]

    def side(self, roles):
        return [i["label"] for i in self.menu(roles) if not i.get("tab_only")]

    def test_a_manager_has_their_pages_and_one_library_tab(self):
        self.assertEqual(self.tabs(["PLM Manager"]),
                         ["Today", "Stuck", "Schedule", "Sync", "Library"])
        self.assertNotIn("Library", self.side(["PLM Manager"]))
        self.assertIn("BOMs", self.side(["PLM Manager"]))

    def test_the_library_tab_holds_every_list_and_opens_an_app_page(self):
        tab = self.menu(["PLM Planner"])[-1]
        self.assertEqual([i["label"] for i in tab["lists"]],
                         ["Parts", "BOMs", "Changes", "Documents"])
        # Parts comes first, and the app has a page for it.
        self.assertEqual(tab["route"], "/plm/parts")
        self.assertEqual(tab["covers"], [i["key"] for i in tab["lists"]])

    def test_a_single_role_gets_the_icons_of_its_mock_up(self):
        icons = {"PLM Manager": "lucide-house", "PLM Engineer": "lucide-house",
                 "PLM Approver": "lucide-circle-check", "PLM Viewer": "lucide-search",
                 "PLM Document Controller": "lucide-file-text", "PLM Supplier": "lucide-package"}
        for role, icon in icons.items():
            self.assertEqual(self.menu([role])[0]["icon"], icon, role)

    def test_an_engineer_has_the_lists_as_tabs(self):
        self.assertEqual(self.tabs(["PLM Engineer"]),
                         ["My work", "Parts", "Changes", "Documents"])

    def test_nobody_gets_a_library_tab_without_lists(self):
        self.assertEqual(self.tabs(["PLM Manager"], readable=()),
                         ["Today", "Stuck", "Schedule", "Sync"])
