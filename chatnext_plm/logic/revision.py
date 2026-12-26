# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Framework-free revision numbering and lifecycle rules."""

import datetime

STATES = ("Draft", "In Review", "Released", "Obsolete", "Cancelled")

TRANSITIONS = {
    "Draft": {"In Review", "Cancelled"},
    "In Review": {"Draft", "Released", "Cancelled"},
    "Released": {"Obsolete"},
    "Obsolete": set(),
    "Cancelled": set(),
}

EDITABLE_STATES = {"Draft"}

MANAGER_ROLES = frozenset({"PLM Manager", "PLM Administrator", "System Manager"})

# Who may move a record by hand. Mirrors the Item Revision workflow, for DocTypes
# that have none; managers may make every transition.
TRANSITION_ROLES = {
    ("Draft", "In Review"): {"PLM Engineer"},
    ("Draft", "Cancelled"): {"PLM Engineer"},
}

# {action: the state it leads to}, as named in the workflow of a revision. A BOM has no
# workflow. Cancelling and retiring one stay on its desk form.
BOM_ACTIONS = {"Submit for Review": "In Review", "Return to Draft": "Draft", "Release": "Released"}


def next_revision(current=None, scheme="alpha"):
    """Next revision label. alpha: A..Z, AA..AZ, BA...; numeric: 1, 2, ..."""
    if scheme not in ("alpha", "numeric"):
        raise ValueError("unknown revision scheme: %s" % scheme)
    if not current:
        return "1" if scheme == "numeric" else "A"
    # An import can store any label.
    if not (current.isdecimal() if scheme == "numeric" else current.isalpha()):
        raise ValueError("Revision %s does not fit the revision scheme %s of this part, "
                         "so there is no next revision" % (current, scheme))
    if scheme == "numeric":
        return str(int(current) + 1)
    cur = current.upper()
    chars = list(cur)
    i = len(chars) - 1
    while i >= 0:
        if chars[i] == "Z":
            chars[i] = "A"
            i -= 1
        else:
            chars[i] = chr(ord(chars[i]) + 1)
            return "".join(chars)
    return "A" + "".join(chars)


def revision_key(label):
    """Sort key: shorter alpha labels first, then lexical; numerics by value."""
    if str(label).isdigit():
        return (0, 0, int(label), "")
    return (1, len(label), 0, label.upper())


def latest_revision(labels):
    labels = list(labels)
    return max(labels, key=revision_key) if labels else None


def make_name(part_number, revision):
    return "%s-%s" % (part_number, revision)


def can_transition(from_state, to_state):
    return to_state in TRANSITIONS.get(from_state, set())


def check_transition(from_state, to_state):
    if from_state not in TRANSITIONS or to_state not in TRANSITIONS:
        raise ValueError("unknown state: %s -> %s" % (from_state, to_state))
    if not can_transition(from_state, to_state):
        raise ValueError("illegal transition %s -> %s" % (from_state, to_state))


def field_values(record, fields):
    """Field values to compare: a stored date equals the same date sent as text by a form."""
    values = [record.get(field) or None for field in fields]
    return [str(v) if isinstance(v, (datetime.date, datetime.datetime)) else v for v in values]


def changed_fields(before, after, fields):
    old, new = field_values(before, fields), field_values(after, fields)
    return [field for field, was, now in zip(fields, old, new) if was != now]


def is_editable(state):
    return state in EDITABLE_STATES


def released_to_obsolete(revisions, new_released):
    """Given [(name, state)] for one part number, return names that must become
    Obsolete when new_released is released (one Released per part)."""
    return [n for n, s in revisions if s == "Released" and n != new_released]


def role_may_transition(from_state, to_state, roles):
    return bool(set(roles) & (MANAGER_ROLES | TRANSITION_ROLES.get((from_state, to_state), set())))


def bom_actions(state, roles):
    """What a holder of these roles may do with a BOM in this state."""
    return [action for action, to in BOM_ACTIONS.items()
            if can_transition(state, to) and role_may_transition(state, to, roles)]


def left_behind(revision_state, bom_state, change=None):
    """Whether a BOM is out of step with its revision until somebody moves it.

    The revision went ahead by itself, or it is a Draft again while its BOM is still
    locked for review. An open change order would release the two together.
    """
    waiting = {"Draft": ("In Review",), "In Review": ("Draft", "In Review"), "Released": ("Draft", "In Review")}
    return bom_state in waiting.get(revision_state, ()) and not change
