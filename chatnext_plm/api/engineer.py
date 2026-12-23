# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
import frappe

from chatnext_plm.api.guard import require_roles, session_user
from chatnext_plm.logic import eco_logic

ROLES = ("PLM Engineer",)
UNFINISHED = tuple(s for s in eco_logic.STATES
                   if s not in (eco_logic.RELEASED, eco_logic.CANCELLED))


@frappe.whitelist()
def get_workbench():
    """Counts and queues of the caller's own work."""
    require_roles(*ROLES)
    user = session_user()
    drafts = frappe.get_list(
        "PLM Item Revision", filters={"owner": user, "state": "Draft"},
        fields=["name", "part_number", "revision", "title", "state", "modified"],
        order_by="modified desc", limit=50)
    ecos = frappe.get_list(
        "PLM ECO", filters={"requested_by": user, "state": ["in", list(UNFINISHED)]},
        fields=["name", "title", "state", "modified"], order_by="modified desc", limit=50)
    docs = frappe.get_list(
        "PLM Document", filters={"checked_out_by": user},
        fields=["name", "title", "version"], limit=50)
    return {"drafts": drafts, "ecos": ecos, "checked_out": docs}
