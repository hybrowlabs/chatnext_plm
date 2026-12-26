# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Which roles an administrator can hand out, and whether a team can finish a change.

Nothing here imports frappe."""

from chatnext_plm import permissions_matrix as pm
from chatnext_plm.logic import eco_logic

# PLM Sync is left out: it is for the sync service, not for a person.
STARTER_ROLES = {
    pm.ENGINEER: "Designs parts and raises changes",
    pm.APPROVER: "Approves changes",
    pm.MANAGER: "Releases parts and changes",
    pm.VIEWER: "Reads released parts",
}
MORE_ROLES = {
    pm.QUALITY: "Checks changes for quality",
    pm.PLANNER: "Plans production and stock",
    pm.DOC_CONTROLLER: "Controls documents and supplier shares",
    pm.ADMIN: "Sets up the app and watches the ERPNext sync",
}
OUTSIDE_ROLES = {pm.SUPPLIER: "Works for a supplier and sees only what you share"}
INVITE_ROLES = {**STARTER_ROLES, **MORE_ROLES, **OUTSIDE_ROLES}

NO_CHANGE_TYPE, NO_ENGINEER, NO_APPROVER, NO_MANAGER = "no_change_type", "no_engineer", "no_approver", "no_manager"
OWN_APPROVAL, OWN_RELEASE = "own_approval", "own_release"


def roles_to_look_up(approver_roles):
    return sorted({*approver_roles, *eco_logic.DECIDER_ROLES, pm.ENGINEER, pm.MANAGER})


def with_invited(users_by_role, people):
    """The holders of each role once these (user, role) pairs are added."""
    holders = {role: set(users) for role, users in users_by_role.items()}
    for user, role in people:
        holders.setdefault(role, set()).add(user)
    return holders


def gaps(approver_roles, users_by_role):
    """What stops this team from finishing a change, as (kind, the roles or people it is about).

    Nobody approves a change or releases a part that they created, so a role with one holder
    can still leave the work of that person stuck."""
    engineers = sorted(users_by_role.get(pm.ENGINEER, ()))
    managers = set(users_by_role.get(pm.MANAGER, ()))
    unheld = eco_logic.roles_without_decider(sorted(approver_roles), users_by_role, [])
    stuck = [e for e in engineers if set(eco_logic.roles_without_decider(
        sorted(approver_roles), users_by_role, [e])) - set(unheld)]
    found = [
        (NO_CHANGE_TYPE, [] if approver_roles else [""]),
        (NO_ENGINEER, [] if engineers else [pm.ENGINEER]),
        (NO_APPROVER, unheld),
        (NO_MANAGER, [] if managers else [pm.MANAGER]),
        (OWN_APPROVAL, stuck),
        (OWN_RELEASE, [e for e in engineers if managers == {e}]),
    ]
    return [(kind, about) for kind, about in found if about]
