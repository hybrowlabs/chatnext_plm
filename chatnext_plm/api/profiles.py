# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""The setup profiles: the change types a new site starts with."""

from collections import defaultdict

import frappe
from frappe import _

from chatnext_plm.api.guard import require_names, require_setup_role
from chatnext_plm.logic import setup_profiles

ECO_TYPE = "PLM ECO Type"


@frappe.whitelist()
def get_profiles():
    """The profiles to choose from, and which one the change types of this site match."""
    require_setup_role()
    roles = defaultdict(set)
    for row in frappe.get_all("PLM ECO Type Role", filters={"parenttype": ECO_TYPE}, fields=["parent", "role"]):
        roles[row.parent].add(row.role)
    return [{"key": key, "title": _(profile["title"]), "description": _(profile["description"]),
             "applied": setup_profiles.is_applied(key, roles)}
            for key, profile in setup_profiles.PROFILES.items()]


@frappe.whitelist(methods=["POST"])
def apply_profile(profile=None, part_number_series=None):
    """Create the change types of a setup profile. A type that already exists stays as it is.

    Without a profile only the series is saved, for a company that has change types of its own."""
    require_setup_role()
    if part_number_series and not profile:
        _set_part_number_series(part_number_series)
        return {"created": [], "kept": []}
    require_names(profile)
    if profile not in setup_profiles.PROFILES:
        frappe.throw(_("Unknown setup profile {0}").format(frappe.utils.escape_html(profile)))
    created, kept = [], []
    for record in setup_profiles.eco_types(profile):
        name = record["type_name"]
        if frappe.db.exists(ECO_TYPE, name):
            kept.append(name)
        else:
            frappe.get_doc(dict(record, doctype=ECO_TYPE)).insert()
            created.append(name)
    if part_number_series:
        _set_part_number_series(part_number_series)
    return {"created": created, "kept": kept}


def _set_part_number_series(series):
    require_names(series)
    if not series.strip():
        return
    settings = frappe.get_doc("PLM Settings")
    settings.part_number_series = series
    settings.save(ignore_permissions=True)  # a System Manager can only read PLM Settings
