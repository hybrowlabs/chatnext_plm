# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""The guided setup of a new site, at /plm/setup.

Its place and whether it is closed are in PLM Settings, so every administrator sees the same.
A System Manager can only read PLM Settings, so these methods check the role and then write
the two fields directly.
"""

import frappe
from frappe import _

from chatnext_plm.api import profiles, readiness
from chatnext_plm.api.guard import may_set_up, require_names, require_roles, require_setup_role
from chatnext_plm.chatnext_plm import part_numbers
from chatnext_plm.logic import setup_steps

SETTINGS = "PLM Settings"


def _state():
    checks = setup_steps.site_checks(readiness.get_readiness())
    choices = profiles.get_profiles()
    series = part_numbers.series_in_use()
    applied = next((choice["title"] for choice in choices if choice["applied"]), None)
    steps = setup_steps.steps({
        setup_steps.SITE: setup_steps.site(checks),
        setup_steps.PROFILE: setup_steps.profile(
            frappe.get_all(profiles.ECO_TYPE, pluck="name"), applied, series)})
    return {"checks": checks, "profiles": choices, "series": series, "steps": steps}


@frappe.whitelist()
def get_setup():
    """What the setup page shows: the step to open, each step's state, the checks and the profiles."""
    require_setup_role()
    return dict(_state(), step=setup_steps.resume_at(frappe.db.get_single_value(SETTINGS, "setup_step")))


@frappe.whitelist()
def get_open_setup():
    """What the administrator's page says about the setup, or None when it is closed or not for this user.

    Not part of admin.get_health: the site check can take seconds, and the failed syncs need not wait for it.
    """
    require_roles("PLM Administrator", "System Manager")
    if not may_set_up() or frappe.db.get_single_value(SETTINGS, "setup_closed"):
        return None
    return {"steps_left": sum(not step["done"] for step in _state()["steps"])}


@frappe.whitelist()
def get_next_part_number(series=None):
    """The number the next part would get from this series, or from the one in use. Uses none up."""
    require_setup_role()
    if series:
        require_names(series)
    return {"number": part_numbers.preview(series)}


@frappe.whitelist(methods=["POST"])
def save_step(step):
    """Remember the step, so that a reload or another administrator goes on from it."""
    require_setup_role()
    if step not in setup_steps.KEYS:
        frappe.throw(_("Unknown setup step"))
    frappe.db.set_single_value(SETTINGS, "setup_step", step)


@frappe.whitelist(methods=["POST"])
def close_setup():
    """Finish or dismiss the setup for everyone. PLM Settings can show it again."""
    require_setup_role()
    frappe.db.set_single_value(SETTINGS, "setup_closed", 1)
