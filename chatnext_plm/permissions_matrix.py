# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPLv3. See LICENSE.
"""Framework-free role and permission matrix for Chatnext PLM.

This module is the single source of truth for:

* the Role records the app ships (``ROLES``),
* the DocType permission rows (``permission_rows``) that DocType JSON files
  must contain (checked by ``tests/test_roles_permissions.py``),
* which lifecycle states a restricted role may see
  (``visible_states`` / ``query_condition``).

Nothing here imports ``frappe`` so it can be unit-tested without a site.
"""

from __future__ import annotations

# --------------------------------------------------------------------------
# Roles
# --------------------------------------------------------------------------

ENGINEER = "PLM Engineer"
APPROVER = "PLM Approver"
MANAGER = "PLM Manager"
SYSTEM_MANAGER = "System Manager"  # stock Frappe role; mirrors PLM Manager rights
SYNC = "PLM Sync"
VIEWER = "PLM Viewer"
PLANNER = "PLM Planner"
QUALITY = "PLM Quality Manager"
SUPPLIER = "PLM Supplier"
DOC_CONTROLLER = "PLM Document Controller"
ADMIN = "PLM Administrator"

# role -> (persona, desk_access, description)
ROLES: dict[str, dict] = {
    ENGINEER: {"persona": "Design engineer", "desk_access": 1,
               "description": "Creates and edits draft items, BOMs, documents and ECOs."},
    APPROVER: {"persona": "ECO approver / reviewer", "desk_access": 1,
               "description": "Reviews and decides ECO approval steps."},
    MANAGER: {"persona": "PLM manager", "desk_access": 1,
              "description": "Owns lifecycle configuration, may force-obsolete and manage ECO types."},
    SYNC: {"persona": "Integration (service)", "desk_access": 0,
           "description": "Service role allowed to write sync fields and sync logs."},
    VIEWER: {"persona": "Read-only stakeholder", "desk_access": 1,
             "description": "Read access to released PLM records only."},
    PLANNER: {"persona": "Manufacturing / production planner", "desk_access": 1,
              "description": "Reads released data and ECOs to plan production."},
    QUALITY: {"persona": "Quality manager", "desk_access": 1,
              "description": "Reviews changes and documents for compliance."},
    SUPPLIER: {"persona": "Purchasing / supplier collaborator", "desk_access": 0,
               "description": "External, restricted: sees only what is shared, through the supplier page."},
    DOC_CONTROLLER: {"persona": "Document controller", "desk_access": 1,
                     "description": "Controls document release, force check-in and obsolescence."},
    ADMIN: {"persona": "Administrator", "desk_access": 1,
            "description": "Configures the app and runs sync maintenance."},
}

#: Roles that may bypass a document check-out held by someone else.
FORCE_CHECKIN_ROLES = frozenset({MANAGER, DOC_CONTROLLER, ADMIN})
#: Roles that may move a record Released -> Obsolete outside of an ECO.
FORCE_OBSOLETE_ROLES = frozenset({MANAGER, DOC_CONTROLLER, ADMIN})
#: Roles allowed to write the system-owned ``sync_*`` / ERPNext link fields.
SYNC_WRITE_ROLES = frozenset({SYNC, MANAGER, ADMIN})
#: Roles allowed to record an approval decision on an ECO.
APPROVAL_ROLES = frozenset({APPROVER, QUALITY, MANAGER})

# --------------------------------------------------------------------------
# DocType permissions
# --------------------------------------------------------------------------

PERM_FLAGS = ("read", "write", "create", "delete", "report", "export",
              "print", "email", "share")

ITEM_REVISION = "PLM Item Revision"
DOCUMENT = "PLM Document"
BOM = "PLM BOM"
ECO = "PLM ECO"
ECO_TYPE = "PLM ECO Type"
ECR = "PLM ECR"
SYNC_LOG = "PLM Sync Log"
DOWNLOAD_LOG = "PLM Document Download Log"
SETTINGS = "PLM Settings"
ADOPTION_RUN = "PLM Adoption Run"
PART_CLASS = "PLM Part Class"
REGISTRY = "PLM Extension Registry"
CAD_FILE = "PLM CAD File"
CAD_REFERENCE = "PLM CAD Reference"
CAD_CHECKOUT = "PLM CAD Checkout"
CAD_CHECKIN = "PLM CAD Check-in"
CAD_SETTINGS = "PLM CAD Settings"

R = ("read", "report", "print")
RW = ("read", "write", "report", "print", "email", "share", "export")
RWC = RW + ("create",)
ALL = RWC + ("delete",)
SERVER_WRITTEN = ("read", "report", "export")

# doctype -> role -> flags at permlevel 0
MATRIX: dict[str, dict[str, tuple[str, ...]]] = {
    ITEM_REVISION: {
        ENGINEER: RWC, APPROVER: R, MANAGER: ALL, VIEWER: R, PLANNER: R,
        QUALITY: R, DOC_CONTROLLER: R, ADMIN: ALL, SYNC: ("read",),
    },
    BOM: {
        ENGINEER: RWC, APPROVER: R, MANAGER: ALL, VIEWER: R, PLANNER: R,
        QUALITY: R, ADMIN: ALL, SYNC: ("read",),
    },
    DOCUMENT: {
        ENGINEER: RWC, APPROVER: R, MANAGER: ALL, VIEWER: R, PLANNER: R,
        QUALITY: RW, DOC_CONTROLLER: ALL, ADMIN: ALL,
    },
    ECO: {
        ENGINEER: RWC, APPROVER: RW, MANAGER: ALL, PLANNER: R, QUALITY: RW,
        VIEWER: R, ADMIN: ALL, DOC_CONTROLLER: R,
    },
    ECR: {
        ENGINEER: RWC, APPROVER: R, MANAGER: ALL, PLANNER: RWC, QUALITY: RWC,
        ADMIN: ALL, DOC_CONTROLLER: R,
    },
    ECO_TYPE: {
        MANAGER: ALL, ADMIN: ALL, ENGINEER: ("read",), APPROVER: ("read",),
        QUALITY: ("read",),
    },
    PART_CLASS: {
        MANAGER: ALL, ADMIN: ALL,
        **{role: R for role in (ENGINEER, APPROVER, VIEWER, PLANNER, QUALITY, DOC_CONTROLLER)},
        SYNC: ("read",),
    },
    SYNC_LOG: {
        MANAGER: ("read", "report", "export"), ADMIN: ALL,
        SYNC: ("read", "create", "write"),
    },
    # Audit trail: rows are inserted by the server only.
    DOWNLOAD_LOG: {role: ("read", "report", "export") for role in (MANAGER, DOC_CONTROLLER, ADMIN)},
    # Written by the background job only.
    ADOPTION_RUN: {role: ("read", "report", "export") for role in (MANAGER, ADMIN)},
    # Holds outbound endpoints and their secrets.
    REGISTRY: {ADMIN: ("read", "write", "create"), MANAGER: ("read",)},
    SETTINGS: {ADMIN: ("read", "write", "create"), MANAGER: ("read",)},
    # The SolidWorks connector writes these. `cad/access.py` limits each one to its documents.
    **{doctype: {role: SERVER_WRITTEN for role in (ENGINEER, APPROVER, MANAGER, VIEWER, PLANNER,
                                                   QUALITY, DOC_CONTROLLER, ADMIN)}
       for doctype in (CAD_FILE, CAD_REFERENCE, CAD_CHECKOUT)},
    CAD_CHECKIN: {role: SERVER_WRITTEN for role in (ENGINEER, MANAGER, ADMIN)},
    CAD_SETTINGS: {ADMIN: ("read", "write", "create"), MANAGER: ("read",)},
}

# Fields of the DocType that are system-owned (permlevel 1): who can write.
PERMLEVEL1: dict[str, dict[str, tuple[str, ...]]] = {
    ITEM_REVISION: {SYNC: ("read", "write"), MANAGER: ("read", "write"),
                    ADMIN: ("read", "write"), ENGINEER: ("read",),
                    APPROVER: ("read",), QUALITY: ("read",), PLANNER: ("read",)},
    BOM: {SYNC: ("read", "write"), MANAGER: ("read", "write"),
          ADMIN: ("read", "write"), ENGINEER: ("read",), APPROVER: ("read",),
          QUALITY: ("read",), PLANNER: ("read",)},
    # impact_summary: ERPNext figures, written by the server, hidden from Viewers.
    ECO: {role: ("read",) for role in (ENGINEER, APPROVER, MANAGER, QUALITY, PLANNER, DOC_CONTROLLER, ADMIN)},
    # computer, folder: a folder often holds the name of a person.
    CAD_CHECKOUT: {role: ("read",) for role in (ENGINEER, MANAGER, ADMIN)},
}

#: Child tables carry no permissions of their own (they inherit the parent).
CHILD_DOCTYPES = frozenset({
    "PLM BOM Line", "PLM ECO Item", "PLM ECO Approval", "PLM ECO Task",
    "PLM Document Link",
    "PLM Document Version", "PLM ECO Type Approver", "PLM Part Class Attribute",
    "PLM Extension", "PLM Webhook Endpoint",
    "PLM CAD Configuration", "PLM CAD Property Map",
})

#: Document state that restricted roles are limited to.
RELEASED = "Released"

#: role -> doctype -> states visible. Roles absent here see every state.
STATE_RESTRICTED: dict[str, dict[str, tuple[str, ...]]] = {
    VIEWER: {ITEM_REVISION: (RELEASED,), BOM: (RELEASED,), DOCUMENT: (RELEASED,),
             ECO: ("Approved", "Released")},
}


def roles() -> list[str]:
    return list(ROLES)


def permission_rows(doctype: str) -> list[dict]:
    """Frappe ``permissions`` rows for *doctype* (empty for child tables)."""
    rows: list[dict] = []
    for level, table in ((0, MATRIX), (1, PERMLEVEL1)):
        for role, flags in table.get(doctype, {}).items():
            rows.append(_row(role, level, flags))
            if role == MANAGER:
                rows.append(_row(SYSTEM_MANAGER, level, flags))
    return sorted(rows, key=lambda r: (r["permlevel"], r["role"]))


def _row(role: str, level: int, flags) -> dict:
    row = {"role": role, "permlevel": level}
    row.update({f: 1 for f in PERM_FLAGS if f in flags})
    return row


def _effective(role_names):
    """System Manager carries the PLM Manager rows (see ``permission_rows``)."""
    return [MANAGER if r == SYSTEM_MANAGER else r for r in role_names]


def can(role_names, doctype: str, perm: str, permlevel: int = 0) -> bool:
    """True when any of *role_names* holds *perm* on *doctype* at *permlevel*."""
    table = (MATRIX if permlevel == 0 else PERMLEVEL1).get(doctype, {})
    return any(perm in table.get(r, ()) for r in _effective(role_names))


def visible_states(role_names, doctype: str):
    """States a user with *role_names* may see, or ``None`` for all.

    A user holding any unrestricted role that can read the DocType sees all
    states; otherwise the union of the restricted roles' states applies.
    """
    readers = [r for r in _effective(role_names) if "read" in MATRIX.get(doctype, {}).get(r, ())]
    if not readers:
        return ()
    states: set[str] = set()
    for role in readers:
        allowed = STATE_RESTRICTED.get(role, {}).get(doctype)
        if allowed is None:
            return None
        states.update(allowed)
    return tuple(sorted(states))


def _quote(value: str) -> str:
    return "'" + str(value).replace("\\", "\\\\").replace("'", "''") + "'"


def query_condition(role_names, doctype: str, escape=_quote) -> str:
    """SQL condition for ``permission_query_conditions`` hooks ("" = no limit)."""
    table = "`tab%s`" % doctype
    states = visible_states(role_names, doctype)
    parts: list[str] = []
    if states is not None:
        if not states:
            return "1=0"
        parts.append("%s.`state` in (%s)" % (table, ", ".join(escape(s) for s in states)))
    return " and ".join(parts)


def record_visible(role_names, doctype: str, state: str) -> bool:
    """Per-document counterpart of :func:`query_condition` (``has_permission``)."""
    states = visible_states(role_names, doctype)
    return states is None or state in states


def role_fixture() -> list[dict]:
    """Records for ``fixtures/role.json``."""
    return [
        {"doctype": "Role", "name": name, "role_name": name, "desk_access": meta["desk_access"],
         "disabled": 0, "is_custom": 1, "two_factor_auth": 0}
        for name, meta in ROLES.items()
    ]
