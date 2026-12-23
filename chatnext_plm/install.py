# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Install / uninstall hooks for the ERPNext custom fields."""

import frappe

from chatnext_plm.logic.custom_fields import custom_fields


def after_install():
    ensure_custom_fields()


def ensure_custom_fields():
    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

    grouped = {}
    for f in custom_fields():
        grouped.setdefault(f["dt"], []).append({k: v for k, v in f.items() if k not in ("doctype", "dt", "name")})
    create_custom_fields(grouped, update=True)


def before_uninstall():
    """Remove only our plm_* custom fields; ERPNext records stay intact."""
    for f in custom_fields():
        name = f["name"]
        if frappe.db.exists("Custom Field", name):
            frappe.delete_doc("Custom Field", name, force=True, ignore_permissions=True)
