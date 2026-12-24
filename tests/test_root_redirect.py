# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Opening the site root or the bare app route lands each persona on their own page (#197)."""

import sys
import types
import unittest
from unittest import mock

from chatnext_plm import hooks
from tests.fake_frappe import FrappeTest, Row


class RedirectPage:
    def __init__(self, path, http_status_code=301):
        self.path, self.status = path, http_status_code

    def render(self):
        return self.status, sys.modules["frappe"].flags.redirect_location


class TestRootRedirect(FrappeTest):
    def renderer(self, request_path, home):
        path, name = hooks.page_renderer[0].removeprefix("chatnext_plm.").rsplit(".", 1)
        module = self.load(path)
        self.frappe.local = Row(request=Row(path=request_path))
        utils = types.ModuleType("frappe.website.utils")
        utils.get_home_page = lambda: home
        redirect = types.ModuleType("frappe.website.page_renderers.redirect_page")
        redirect.RedirectPage = RedirectPage
        stubs = {"frappe.website": types.ModuleType("frappe.website"), utils.__name__: utils,
                 "frappe.website.page_renderers": types.ModuleType("frappe.website.page_renderers"),
                 redirect.__name__: redirect}
        patcher = mock.patch.dict(sys.modules, stubs)
        patcher.start()
        self.addCleanup(patcher.stop)
        # Frappe hands the renderer the resolved endpoint, not the requested path.
        return getattr(module, name)("plm", 200)

    def test_persona_is_sent_to_own_page(self):
        for request_path in ("/", "/index", "/plm", "/plm/"):
            page = self.renderer(request_path, "plm/supplier")
            self.assertTrue(page.can_render(), request_path)
            self.assertEqual(page.render(), (302, "/plm/supplier"), request_path)

    def test_other_pages_and_other_users_are_left_alone(self):
        for request_path, home in (("/plm/supplier", "plm/supplier"), ("/plm/viewer", "plm/engineer"),
                                   ("/login", "plm/engineer"), ("/", "desk"), ("/", "login")):
            self.assertFalse(self.renderer(request_path, home).can_render(), (request_path, home))

    def test_rendering_outside_a_request(self):
        page = self.renderer("/", "plm/supplier")
        del self.frappe.local["request"]
        self.assertFalse(page.can_render())


if __name__ == "__main__":
    unittest.main()
