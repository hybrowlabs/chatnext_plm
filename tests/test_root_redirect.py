# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Opening the site root or the bare app route lands each persona on their own page (#197)."""

import sys
import types
import unittest
from unittest import mock

from chatnext_plm import hooks
from tests.fake_frappe import FrappeTest, Row


class Redirect(Exception):
    def __init__(self, http_status_code=301):
        self.http_status_code = http_status_code


class RequestRedirect(Exception):
    code, new_url = 308, "/moved"


def route_rules(path):
    if path == "old":
        raise RequestRedirect
    return "resolved:" + path


class TestRootRedirect(FrappeTest):
    def resolve(self, request_path, home="plm/supplier", path=None):
        """What the hook answers: an endpoint, or (status, location) for a redirect."""
        module, name = hooks.website_path_resolver[0].removeprefix("chatnext_plm.").rsplit(".", 1)
        handler = getattr(self.load(module), name)
        self.frappe.Redirect = Redirect
        self.frappe.local = Row(request=Row(path=request_path) if request_path is not None else None)
        stubs = {n: types.ModuleType(n) for n in (
            "frappe.website", "frappe.website.utils", "frappe.website.path_resolver",
            "werkzeug", "werkzeug.routing", "werkzeug.routing.exceptions")}
        stubs["frappe.website.utils"].get_home_page = lambda: home
        stubs["frappe.website.path_resolver"].resolve_path = route_rules
        stubs["werkzeug.routing.exceptions"].RequestRedirect = RequestRedirect
        with mock.patch.dict(sys.modules, stubs):
            try:
                return handler((request_path or "").strip("/") if path is None else path)
            except Redirect as e:
                return e.http_status_code, self.frappe.flags.redirect_location

    def test_persona_is_sent_to_own_page(self):
        for request_path in ("/", "/index", "/plm", "/plm/"):
            self.assertEqual(self.resolve(request_path), (302, "/plm/supplier"), request_path)

    def test_other_pages_and_other_users_resolve_as_before(self):
        for request_path, home in (("/plm/supplier", "plm/supplier"), ("/plm/viewer", "plm/engineer"),
                                   ("/login", "plm/engineer"), ("/", "desk"), ("/", "login")):
            self.assertEqual(self.resolve(request_path, home),
                             "resolved:" + request_path.strip("/"), (request_path, home))

    def test_a_system_manager_without_a_plm_role_is_sent_to_the_setup(self):
        self.frappe.roles = ["System Manager"]
        self.assertEqual(self.resolve("/plm", "desk"), (302, "/plm/admin"))
        self.assertEqual(self.resolve("/", "desk"), "resolved:")
        self.assertEqual(self.resolve("/plm", "plm/engineer"), (302, "/plm/engineer"))

    def test_route_rule_redirects_still_work(self):
        self.assertEqual(self.resolve("/old"), (308, "/moved"))

    def test_validating_a_path_during_another_request(self):
        # Role and Portal Settings validate home pages through the same resolver.
        for request_path in ("/api/method/x", None):
            self.assertEqual(self.resolve(request_path, path="plm"), "resolved:plm")


if __name__ == "__main__":
    unittest.main()
