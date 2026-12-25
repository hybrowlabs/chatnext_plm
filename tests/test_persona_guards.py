# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""Each persona passes the role guard of every method its pages call (#428)."""
import inspect
import json
import re

from chatnext_plm.logic import persona
from tests.fake_frappe import FrappeTest
from tests.test_studio_app import pages

#: Filter the answer by the caller, or check the document permission in place of a role.
NO_ROLE_GUARD = {"chatnext_plm.api.common.get_navigation", "chatnext_plm.api.common.get_user_name",
                 "chatnext_plm.api.counts.get_counts",
                 # everyone may read and mark their own messages
                 "chatnext_plm.api.common.get_notifications",
                 "chatnext_plm.api.common.mark_notifications_read",
                 "chatnext_plm.sync_jobs.retry_sync"}
PRACTICE = "chatnext_plm.api.first_change.set_practice_mode"
METHOD = re.compile(r"chatnext_plm\.(?:api\.\w+|sync_jobs)\.\w+")


class Passed(Exception):
    pass


def reachable(home_page, role):
    """The persona's home and menu pages and every page they link to, as page JSON text."""
    texts = {page["route"].split("/:")[0].strip("/"): (page["page_name"], str(page))
             for page in pages().values()}
    detail = re.compile(r"/plm/(part|shared-part|review|impact|work-orders|shares|share|checkouts|decided|document-release|release|stuck|schedule|sync-log|setup|sync|new-change|changes|change|request|parts|new-part|compare|bom|documents|document|edit-part|add-document|notifications|first-change)\b")
    todo = [route for route, (name, _) in texts.items() if name == home_page]
    lists = [] if role == "PLM Supplier" else [doctype for _, doctype in persona.NAV_LISTS]  # no desk
    menu = persona.navigation([role], lists)
    todo += [i["route"][len("/plm/"):] for i in menu if i["route"].startswith("/plm/")
             and i["route"][len("/plm/"):] in texts]  # the side bar links these
    seen = []
    while todo:
        route = todo.pop()
        if route not in seen:
            seen.append(route)
            links = detail.findall(texts[route][1])
            if route == "part" and role != "PLM Engineer":
                links = [link for link in links if link not in ("new-change", "bom", "document",
                                                             "edit-part", "add-document")]  # engineers only
            if route == "documents" and role != "PLM Engineer":
                links = [link for link in links if link != "document"]  # hidden by can_open
            todo.extend(links)
    return {route: texts[route][1] for route in seen}


class TestPersonaGuards(FrappeTest):
    def refusal(self, method, role):
        """True when the role guard of ``method`` refuses a user who holds only ``role``."""
        module_name, name = method[len("chatnext_plm."):].rsplit(".", 1)
        module = self.load(module_name)
        guard = self.load("api.guard").require_roles

        def stop_after_guard(*allowed):
            guard(*allowed)
            raise Passed

        module.require_roles = stop_after_guard
        setup_guard = self.load("api.guard").require_setup_role

        def stop_after_setup_guard():
            setup_guard()
            raise Passed

        module.require_setup_role = stop_after_setup_guard
        function = getattr(module, name)
        arguments = [None for p in inspect.signature(function).parameters.values() if p.default is p.empty]
        self.frappe.roles = [role]
        try:
            function(*arguments)
        except Passed:
            return False
        except self.frappe.PermissionError:
            return True
        self.fail(method + " has no role guard")

    def test_every_persona_may_call_what_its_pages_call(self):
        refused, visited, checked = [], set(), 0
        for who in persona.PERSONAS:
            found = reachable(who.home_page, who.role)
            self.assertTrue(found, who.home_page)
            visited.update(found)
            for route, text in found.items():
                methods = set(METHOD.findall(text)) - NO_ROLE_GUARD
                if who.role != "PLM Engineer":
                    methods.discard("chatnext_plm.api.engineer.apply_part_action")  # no actions offered
                    methods.discard("chatnext_plm.api.engineer.apply_bom_action")  # nor here
                    methods.discard("chatnext_plm.api.engineer.submit_change")  # hidden by can_submit
                if who.role != "PLM Administrator":
                    methods.discard(PRACTICE)  # hidden by can_set_up, see below
                for method in sorted(methods):
                    checked += 1
                    if self.refusal(method, who.role):
                        refused.append((who.key, route, method))
        self.assertEqual(refused, [])
        self.assertEqual(len(visited), len(pages()), "a page no persona reaches is not checked")
        self.assertGreater(checked, 0)

    def test_only_who_may_set_up_sees_the_practice_mode_buttons(self):
        """The guide is open to everyone, but its practice mode buttons are not."""
        page = next(p for p in pages().values() if p["route"].strip("/") == "first-change")
        found = []

        def walk(node, shown):
            if isinstance(node, list):
                for child in node:
                    walk(child, shown)
            elif isinstance(node, dict):
                shown = shown + [str(node.get("visibilityCondition") or "")]
                if PRACTICE in str(node.get("componentEvents") or ""):
                    found.append(any("can_set_up" in condition for condition in shown))
                for child in node.values():
                    walk(child, shown)

        blocks = page["blocks"]
        walk(json.loads(blocks) if isinstance(blocks, str) else blocks, [])
        self.assertTrue(found)
        self.assertTrue(all(found))

    def test_the_check_sees_a_refusal(self):
        self.assertTrue(self.refusal("chatnext_plm.api.admin.get_health", "PLM Supplier"))
