# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Send ``/`` and the bare Studio app route to the user's own persona page.

Frappe serves the home page at ``/`` without redirecting. The Studio router then
sees ``/`` and opens the app's home, the Viewer page, whoever is logged in.
"""

import frappe

from chatnext_plm.logic.persona import STUDIO_APP_ROUTE

ENTRY_PATHS = ("", "index", STUDIO_APP_ROUTE)


class PersonaHomeRedirect:
    """``page_renderer`` hook. It is asked about every website request."""

    def __init__(self, path=None, http_status_code=None):
        self.home = None

    def can_render(self):
        request = getattr(frappe.local, "request", None)
        if not request or request.path.strip("/") not in ENTRY_PATHS:
            return False
        from frappe.website.utils import get_home_page

        self.home = get_home_page()
        return self.home.startswith(STUDIO_APP_ROUTE + "/")

    def render(self):
        from frappe.website.page_renderers.redirect_page import RedirectPage

        frappe.flags.redirect_location = "/" + self.home
        # Temporary: the target depends on who is logged in.
        return RedirectPage(self.home, 302).render()
