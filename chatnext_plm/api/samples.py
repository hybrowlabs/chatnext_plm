# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Load and remove sample data, for PLM Administrator and System Manager only."""

import frappe

from chatnext_plm import samples
from chatnext_plm.api.guard import require_setup_role


@frappe.whitelist()
def get_sample_status():
    """How many sample records there are, and how many parts of its own the company has."""
    require_setup_role()
    return samples.status()


@frappe.whitelist(methods=["POST"])
def load_sample_data():
    """Add the sample records that are missing. Returns how many of each were added."""
    require_setup_role()
    return samples.load()


@frappe.whitelist()
def preview_removal():
    """What remove_sample_data would delete, and what it would keep and why."""
    require_setup_role()
    return samples.preview_removal()


@frappe.whitelist(methods=["POST"])
def remove_sample_data():
    """Delete the sample records that no company record uses. Returns the same as the preview."""
    require_setup_role()
    return samples.remove()
