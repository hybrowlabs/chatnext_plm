# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

import frappe
from frappe import _
from frappe.model.document import Document

from chatnext_plm.logic import webhooks


class PLMExtensionRegistry(Document):
    """Installed add-ons, for display, and the outbound webhook endpoints."""

    def onload(self):
        self._refresh_extensions()

    def validate(self):
        for row in self.webhooks:
            if not webhooks.is_allowed_url(row.url):
                frappe.throw(_("Row {0}: the webhook URL must be https without a user name").format(row.idx))
        self._refresh_extensions()

    def _refresh_extensions(self):
        installed = frappe.get_installed_apps()
        for row in self.extensions:
            row.status = "Installed" if row.app_name in installed else "Not Installed"
            row.version = _version_of(row.app_name) if row.app_name in installed else None


def _version_of(app):
    """None for an add-on that cannot say; a broken one must not stop the form."""
    try:
        return frappe.get_attr(app + ".__version__")
    except Exception:
        return None
