# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

import frappe

from chatnext_plm.cad.logic.settings import DEFAULT_MAP


def fill_settings():
    """Set the defaults a DocType cannot hold. An administrator's own map is left alone."""
    settings = frappe.get_single("PLM CAD Settings")
    if settings.property_map:
        return
    for row in DEFAULT_MAP:
        settings.append("property_map", row)
    settings.default_unit = "Nos"
    # This unit is made by the ERPNext setup wizard, which may run after this install.
    settings.flags.ignore_links = True
    settings.save()
