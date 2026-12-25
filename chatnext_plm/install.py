# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Install / uninstall hooks for the ERPNext custom fields."""

import frappe

from chatnext_plm.logic.custom_fields import custom_fields


#: ERPNext DocType: its link field, the PLM DocType behind it, and the fields copied from there.
PLM_LINKS = {
    "Item": ("plm_item_revision", "PLM Item Revision", ("plm_revision_label", "plm_lifecycle_state")),
    "BOM": ("plm_bom", "PLM BOM", ("plm_revision_label",)),
}


def after_install():
    ensure_custom_fields()
    clear_links_to_missing_records()


def clear_links_to_missing_records():
    """Release the Items and BOMs of an earlier installation.

    Frappe keeps the column of a deleted custom field. With the field back, a link to a record that
    went with the uninstall would refuse every save. Links to existing records stay, because
    ``install-app --force`` runs this on a site in use.
    """
    for doctype, (link, plm_doctype, copied) in PLM_LINKS.items():
        existing = set(frappe.get_all(plm_doctype, pluck="name"))
        empty = dict.fromkeys((link, *copied))
        for row in frappe.get_all(doctype, filters={link: ["is", "set"]}, fields=["name", link]):
            if row[link] not in existing:
                frappe.db.set_value(doctype, row.name, empty, update_modified=False)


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
