# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""The numbers beside the menu's pages: what waits for the caller there.

Every page asks for these, so each one is a few queries, and none goes past LIMIT rows
where only the number of rows matters. _on_old_bom is the exception.
"""
import frappe
from frappe.utils.caching import redis_cache

from chatnext_plm.api import approver, common, manager, planner, supplier
from chatnext_plm.api.guard import now, session_roles, session_user
from chatnext_plm.logic import eco_logic, persona

LIMIT = 100  # the pages show 99+ from here


def _rows(doctype, **filters):
    return len(frappe.get_list(doctype, filters=filters, pluck="name", limit=LIMIT))


def _sent_back():
    return _rows("PLM ECO", requested_by=session_user(), state=eco_logic.REJECTED)


def _to_decide():
    return len(approver._waiting_ecos(session_user(), session_roles()))


def _ready_to_release():
    return _rows("PLM ECO", state=eco_logic.APPROVED)


def _stuck():
    return len(persona.aging(manager._open_ecos(), now(), manager.AGING_DAYS))


def _failed_syncs():
    return sum(_rows(doctype, sync_status="Failed") for doctype in ("PLM Item Revision", "PLM BOM"))


def _documents_to_release():
    return _rows("PLM Document", state="Draft", version=[">", 0], checked_out_by=["is", "not set"])


def _check_outs():
    return _rows("PLM Document", checked_out_by=["is", "set"])


def _without_stock_decision():
    """Open changes with a line whose stock has no decision, as on the planner's home."""
    ecos = frappe.get_list(
        "PLM ECO", filters={"state": ["in", list(persona.ECO_OPEN_STATES)]}, pluck="name")
    lines = frappe.get_all(
        "PLM ECO Item",
        filters={"parent": ["in", ecos or [""]], "parenttype": "PLM ECO",
                 "item_revision_from": ["is", "set"], "disposition_of_stock": ["is", "not set"]},
        pluck="parent")
    return len(set(lines))


@redis_cache(ttl=60, user=True)
def _on_old_bom():
    """Kept for a minute: the report reads every open Work Order, and no page here changes one."""
    if not planner._reads_work_orders():
        return 0
    return len(planner.old_bom_report.execute()[1])


def _to_confirm():
    user = session_user()
    shares = supplier._shares(user)
    _, visible = supplier._released_shared(user, shares)
    unconfirmed = {s["item_revision"] for s in shares if not s["acknowledged"]}
    return len([r for r in visible if r["name"] in unconfirmed and supplier._has_file(r["name"])])


# Role: {page key in the menu: its count}.
COUNTERS = {
    "PLM Administrator": {"admin": _failed_syncs},
    "PLM Manager": {"manager": _ready_to_release, "stuck": _stuck, "sync": _failed_syncs},
    "PLM Approver": {"approver": _to_decide},
    "PLM Quality Manager": {"quality": _to_decide},
    "PLM Engineer": {"engineer": _sent_back},
    "PLM Document Controller": {"doccontrol": _documents_to_release, "checkouts": _check_outs},
    "PLM Planner": {"planner": _without_stock_decision, "work-orders": _on_old_bom},
    "PLM Supplier": {"supplier": _to_confirm},
}


@frappe.whitelist()
def get_counts():
    """{menu page key: how many things wait there}, only for the caller's own pages."""
    out = {}
    unread = len(frappe.get_all("Notification Log", filters=common.my_notifications(read=0),
                                pluck="name", limit=LIMIT))
    if unread:
        out["notifications"] = unread
    for role in session_roles():
        for key, count in COUNTERS.get(role, {}).items():
            waiting = count()
            if waiting:
                out[key] = waiting
    return out
