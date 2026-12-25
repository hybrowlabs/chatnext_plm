# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Send ``/`` and the bare Studio app route to the user's own persona page.

Frappe serves the home page at ``/`` without redirecting. The Studio router then
sees ``/`` and opens the app's home, the Viewer page, whoever is logged in.

This is a ``website_path_resolver`` hook rather than a ``page_renderer``: Frappe's
Studio renderer is listed before any app's and claims these paths first.
"""

import frappe

from chatnext_plm.logic.persona import BY_KEY, STUDIO_APP_ROUTE, page_route

ENTRY_PATHS = ("", "index", STUDIO_APP_ROUTE)


def resolve(path):
    """Replaces Frappe's ``resolve_path`` for every website request, so it must fall back to it."""
    from werkzeug.routing.exceptions import RequestRedirect

    from frappe.website.path_resolver import resolve_path
    from frappe.website.utils import get_home_page

    # The request path, not ``path``: saving a Role also resolves paths, and must not redirect.
    request = getattr(frappe.local, "request", None)
    if request and request.path.strip("/") in ENTRY_PATHS:
        home = get_home_page()
        if home.startswith(STUDIO_APP_ROUTE + "/"):
            # Temporary: the target depends on who is logged in.
            _redirect("/" + home, 302)
        if request.path.strip("/") == STUDIO_APP_ROUTE and "System Manager" in frappe.get_roles():
            # Who installed the app has no PLM role yet; the setup starts on the administrator's page.
            _redirect(page_route(BY_KEY["admin"]), 302)
    try:
        return resolve_path(path)
    except RequestRedirect as e:
        _redirect(e.new_url, e.code)


def _redirect(location, status):
    frappe.flags.redirect_location = location
    raise frappe.Redirect(status)
