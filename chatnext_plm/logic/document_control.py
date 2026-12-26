# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Framework-free document control rules: check-out, check-in, versions.

A document is described by plain values: ``state``, ``checked_out_by`` (a user
id or empty) and ``versions`` (a list of dicts with a ``version`` number). The
controller applies the returned values to the DocType; nothing here touches
the database.
"""

DOCUMENT_STATES = ("Draft", "Released", "Obsolete")
DOCUMENT_TRANSITIONS = {
    "Draft": {"Released", "Obsolete"},  # Obsolete: a draft that nobody needs any more
    "Released": {"Obsolete"},
    "Obsolete": set(),
}
CHECKOUT_STATES = {"Draft"}


class DocumentControlError(Exception):
    """A document control rule was violated; the message is user-facing."""


def next_version(versions):
    """Next integer version given existing version dicts (0 when none)."""
    numbers = [int(v["version"]) for v in versions or []]
    return (max(numbers) if numbers else 0) + 1


def can_transition(from_state, to_state):
    return to_state in DOCUMENT_TRANSITIONS.get(from_state, set())


def is_editable(state, checked_out_by, user):
    """A document accepts content changes only in Draft and only by the holder."""
    return state in CHECKOUT_STATES and checked_out_by == user


def check_out(state, checked_out_by, user):
    """Validate a check-out; return the new holder (``user``)."""
    if not user:
        raise DocumentControlError("A user is required to check out a document.")
    if state not in CHECKOUT_STATES:
        raise DocumentControlError(
            "Only Draft documents can be checked out; this one is %s." % state
        )
    if checked_out_by:
        if checked_out_by == user:
            raise DocumentControlError("You have already checked out this document.")
        raise DocumentControlError("Already checked out by %s." % checked_out_by)
    return user


def undo_check_out(checked_out_by, user, is_manager=False):
    """Release the lock without a new version; holder, or a manager or document controller."""
    if not checked_out_by:
        raise DocumentControlError("The document is not checked out.")
    if user != checked_out_by and not is_manager:
        raise DocumentControlError(
            "Only %s, a Document Controller or a PLM Manager can cancel this check-out." % checked_out_by
        )
    return ""


def check_in(state, checked_out_by, user, versions, file_url, comment="",
             timestamp=None, is_manager=False):
    """Validate a check-in and build the new version row.

    Only the holder may check in; a manager may force a check-in for someone
    else. A file is mandatory. Returns ``(version_row, new_holder)`` where the
    new holder is always empty (the lock is released).
    """
    if not file_url:
        raise DocumentControlError("Attach a file to check in.")
    if state not in CHECKOUT_STATES:
        raise DocumentControlError("Only Draft documents can be checked in.")
    if not checked_out_by:
        raise DocumentControlError("The document is not checked out.")
    if user != checked_out_by and not is_manager:
        raise DocumentControlError(
            "Only %s can check in; a PLM Manager can force a check-in." % checked_out_by
        )
    row = {
        "version": next_version(versions),
        "file": file_url,
        "checked_in_by": user,
        "checked_in_on": timestamp,
        "comment": comment or "",
    }
    return row, ""


def validate_release(state, checked_out_by, versions):
    """A document can be released only when unlocked and having a version."""
    if not can_transition(state, "Released"):
        raise DocumentControlError("Cannot release a %s document." % state)
    if checked_out_by:
        raise DocumentControlError("Check in the document before releasing it.")
    if not versions:
        raise DocumentControlError("A document needs at least one checked-in version.")


def validate_obsolete(state, checked_out_by):
    """A Released document, or a draft that nobody has checked out, can be retired."""
    if not can_transition(state, "Obsolete"):
        raise DocumentControlError("This document is already Obsolete.")
    if checked_out_by:
        raise DocumentControlError("Check in the document or cancel its check-out first.")
