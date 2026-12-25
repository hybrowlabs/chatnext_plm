# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""The guided first change on a sample part. It only shows the way: every step is done on its normal page."""

import frappe

from chatnext_plm.api.guard import require_roles, require_setup_role, session_roles, session_user
from chatnext_plm.chatnext_plm import notifications, practice
from chatnext_plm.demo.synthetic import CHANGE_TYPE, MARK
from chatnext_plm.logic import eco_logic, first_change

#: A Released sample part without a BOM, so the change needs nothing else.
PART = "SAMPLE-0002"
SHOWN = 3


@frappe.whitelist()
def get_guide():
    """The steps, whose turn it is, and whether practice mode is on."""
    require_roles("PLM Engineer", "PLM Approver", "System Manager")
    held = session_roles()
    out = {"practice": practice.enabled(), "can_set_up": bool({"PLM Administrator", "System Manager"} & set(held)),
           "loaded": False, "steps": []}
    revision = _newest_revision()
    if not revision:
        return out
    change = _open_change(revision.name)
    approver_roles = _approver_roles(change["eco_type"]) if change else _likely_approver_roles()
    authors = [change["owner"], change["requested_by"]] if change else []
    people = _people(approver_roles, [] if not change or practice.allows(change["name"]) else authors)
    decides = bool(change) and practice.may_decide(session_user(), change["name"], *authors)
    return dict(out, loaded=True, needs_other=_needs_other(revision, change, authors),
                **first_change.guide(revision, change, approver_roles, people, held, decides,
                                     bool(frappe.has_permission("Item", "read"))))


@frappe.whitelist()
def get_invitation():
    """The next step for the home pages of the engineer and the manager, or None when there is nothing to try."""
    require_roles("PLM Engineer", "System Manager")
    if not _is_open():
        return None
    now = get_guide()["now"]
    return {"title": now["title"], "mine": now["mine"]}


def _is_open():
    """Whether to lead people here: sample data is loaded, no change is released yet, and no
    administrator has dismissed the setup."""
    if frappe.db.get_single_value("PLM Settings", "checklist_closed"):
        return False
    revision = _newest_revision()
    if not revision or first_change.position(revision, None) == first_change.SEE_ITEM:
        return False
    return not frappe.get_all("PLM ECO", filters={MARK: 0, "state": eco_logic.RELEASED}, limit=1)


def _approver_roles(change_type):
    return frappe.get_all("PLM ECO Type Role", pluck="role", order_by="idx", filters={
        "parent": change_type, "parenttype": "PLM ECO Type"})


def _likely_approver_roles():
    """Before the change exists, its type is not known. The company's own types come first, and one that
    somebody can approve: the sample type asks for a role that a small team does not have."""
    names = sorted(frappe.get_all("PLM ECO Type", pluck="name"), key=lambda name: (name == CHANGE_TYPE, name))
    options = [roles for roles in map(_approver_roles, names) if roles]
    holders = notifications.users_by_role(
        {role for roles in options for role in roles} | set(eco_logic.DECIDER_ROLES))
    open_to = [roles for roles in options if not eco_logic.roles_without_decider(roles, holders, ())]
    return (open_to or options or [[]])[0]


def _needs_other(revision, change, authors):
    """Practice mode is on, but the caller started without it and cannot approve this change."""
    if not practice.enabled() or not revision.previous_revision or revision.state != "Draft":
        return False
    if change:
        return session_user() in authors and not practice.allows(change["name"])
    return not frappe.db.get_value("PLM Item Revision", revision.name, MARK)


def _newest_revision():
    """A revision made with practice mode off has no sample mark, but it is still the one to show."""
    if not frappe.db.exists("PLM Item Revision", {"part_number": PART, MARK: 1}):
        return None
    rows = frappe.get_all(
        "PLM Item Revision", filters={"part_number": PART, "state": ["!=", "Cancelled"]},
        fields=["name", "part_number", "state", "previous_revision", "sync_status", "erpnext_item"],
        order_by="creation desc", limit=1)
    return rows[0] if rows else None


def _open_change(revision):
    ecos = frappe.get_all("PLM ECO Item", pluck="parent", filters={
        "item_revision_to": revision, "parenttype": "PLM ECO"})
    rows = frappe.get_all(
        "PLM ECO", filters={"name": ["in", ecos or [""]], "state": ["!=", "Cancelled"]},
        fields=["name", "state", "eco_type", "owner", "requested_by"], order_by="creation desc", limit=1)
    return rows[0] if rows else None


def _people(approver_roles, authors):
    """{role: names of a few people who can do its steps}. An approver also needs a role that decides."""
    holders = notifications.users_by_role(
        [first_change.ENGINEER, first_change.MANAGER, *approver_roles, *eco_logic.DECIDER_ROLES])
    deciders = {user for role in eco_logic.DECIDER_ROLES for user in holders[role]} - set(authors)
    # The manager releases, and may be the author of the change.
    users = {role: sorted(holders[role]) for role in (first_change.ENGINEER, first_change.MANAGER)}
    for role in approver_roles:
        users.setdefault(role, sorted(deciders & set(holders[role])))
    names = {row["name"]: row["full_name"] or row["name"] for row in frappe.get_all(
        "User", filters={"name": ["in", sorted({u for found in users.values() for u in found}) or [""]]},
        fields=["name", "full_name"])}
    return {role: _first_few(found, names) for role, found in users.items()}


def _first_few(users, names):
    """The caller first, as "You", then a few others."""
    me = session_user()
    ordered = sorted(users, key=lambda user: user != me)
    few = ["You" if user == me else names[user] for user in ordered[:SHOWN]]
    return few + ["others"] if len(users) > SHOWN else few


@frappe.whitelist(methods=["POST"])
def set_practice_mode(on: bool):
    """Let the author of a change of sample records decide on it, or stop that."""
    require_setup_role()
    settings = frappe.get_single("PLM Settings")
    settings.practice_mode = int(on)
    settings.flags.ignore_permissions = True  # a System Manager may set up PLM without its roles
    settings.save()
    return {"practice": practice.enabled()}
