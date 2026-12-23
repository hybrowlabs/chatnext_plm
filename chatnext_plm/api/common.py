# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
import frappe

from chatnext_plm.logic import persona


@frappe.whitelist()
def get_my_home():
    """Route of the caller's persona home page (highest priority role)."""
    return persona.home_route_for(frappe.get_roles())
