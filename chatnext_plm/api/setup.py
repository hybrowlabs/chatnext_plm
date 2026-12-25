# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""The guided setup of a new site, at /plm/setup.

Its place and whether it is closed are in PLM Settings, so every administrator sees the same.
A System Manager can only read PLM Settings, so these methods check the role and then write
its setup fields directly.
"""

import frappe
from frappe import _
from frappe.utils import cint

from chatnext_plm import samples
from chatnext_plm.api import first_change, profiles, readiness
from chatnext_plm.api.guard import may_set_up, require_names, require_roles, require_setup_role
from chatnext_plm.chatnext_plm import part_numbers
from chatnext_plm.logic import setup_steps

SETTINGS = "PLM Settings"
RUN = "PLM Adoption Run"
OWN = {"is_sample": 0}  # what the company made; the samples can be removed again


def _state():
    found = readiness.get_readiness()
    checks = setup_steps.site_checks(found)
    choices = profiles.get_profiles()
    series = part_numbers.series_in_use()
    applied = next((choice["title"] for choice in choices if choice["applied"]), None)
    steps = setup_steps.steps({
        setup_steps.SITE: setup_steps.site(checks),
        setup_steps.PROFILE: setup_steps.profile(
            frappe.get_all(profiles.ECO_TYPE, filters=OWN, pluck="name"), applied, series),
        setup_steps.DATA: setup_steps.data(**samples.status()),
        setup_steps.PEOPLE: setup_steps.people(next(check for check in found if check["key"] == "people"))})
    return {"checks": checks, "profiles": choices, "series": series, "steps": steps}


@frappe.whitelist()
def get_setup():
    """What the setup page shows: the step to open, each step's state, the checks and the profiles."""
    require_setup_role()
    return dict(_state(), step=setup_steps.resume_at(frappe.db.get_single_value(SETTINGS, "setup_step")))


@frappe.whitelist()
def get_open_setup():
    """What the administrator's page says about the setup, or None when there is nothing to say to this user.

    open: whether to lead to the guided setup. checklist: the first things to do, None once they are
    done or dismissed. The setup can be finished while the checklist goes on.

    Not part of admin.get_health: the site check can take seconds, and the failed syncs need not wait for it.
    """
    require_roles("PLM Administrator", "System Manager")
    if not may_set_up():
        return None
    is_open = not frappe.db.get_single_value(SETTINGS, "setup_closed")
    found = {} if frappe.db.get_single_value(SETTINGS, "checklist_closed") else _first_things()
    if setup_steps.checklist_done(found):
        found = {}
    if not is_open and not found:
        return None
    steps = _state()["steps"]
    if found:
        found[setup_steps.READY] = next(step["done"] for step in steps if step["key"] == setup_steps.SITE)
    return {"open": is_open, "steps_left": sum(not step["done"] for step in steps),
            "checklist": setup_steps.checklist(
                found, frappe.has_permission, bool(first_change.get_invitation())) if found else None}


def _first_things():
    """{key: done} for the checklist without the site check, from the company's own records."""
    def exists(doctype, **filters):
        return bool(frappe.get_all(doctype, filters=dict(OWN, **filters), limit=1))

    found = {
        setup_steps.CHOSEN: exists(profiles.ECO_TYPE),
        setup_steps.PARTS: exists("PLM Item Revision"),
        setup_steps.TEAM: readiness.people_ready(),
        setup_steps.RELEASED: exists("PLM ECO", state="Released"),
    }
    # Adopting an item marks it as synced too, but nothing was released to ERPNext then.
    synced = exists("PLM Item Revision", sync_status="Synced", adopted=0)
    if synced or frappe.db.get_single_value(SETTINGS, "enable_release_sync") != 0:
        found[setup_steps.SYNCED] = synced
    return found


@frappe.whitelist()
def get_data_sources():
    """What the site has to start with: its own parts, the samples, the ERPNext Items and the latest adoption run."""
    require_setup_role()
    runs = frappe.get_all(RUN, fields=["name", "status", "progress", "parts_adopted", "boms_adopted", "message"],
                          order_by="creation desc", limit=1)
    return dict(samples.status(), items=frappe.db.count("Item", {"disabled": 0}), run=runs[0] if runs else None)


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
def close_setup(dismiss=0):
    """Finish the setup for everyone, or dismiss it with its checklist. PLM Settings can show both again."""
    require_setup_role()
    frappe.db.set_single_value(SETTINGS, "setup_closed", 1)
    if cint(dismiss):
        frappe.db.set_single_value(SETTINGS, "checklist_closed", 1)
