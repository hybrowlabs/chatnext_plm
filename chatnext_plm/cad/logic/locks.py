# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Who may take a file, and where it is held."""

from chatnext_plm.cad.logic.problem import Problem, _

LONGEST_COMPUTER = 140  # the length of a Data field
LONGEST_FOLDER = 500  # longer than a Windows path normally is


def place_problems(computer, folder):
    """A lock says on which computer and in which folder the file is being changed."""
    if not _text(computer, LONGEST_COMPUTER) or not _text(folder, LONGEST_FOLDER):
        return [Problem(_("Send the name of the computer and the folder of the file."))]
    return []


def problem(file, user, place):
    """Return the Problem that keeps this user from holding the file in this place, or None."""
    name = file["file_name"]
    if file["is_library"]:
        return Problem(_("{0} is a library part. It cannot be checked out."), name)
    if file["state"] == "Released":
        return Problem(_("{0} is Released. Revise it first."), name)
    if file["state"] != "Draft":
        return Problem(_("{0} is {1} and cannot be checked out."), name, file["state"])
    if not file["held_by"]:
        return None
    if file["held_by"] != user:
        return _held_by_another(file)
    # A lock taken in the browser has no place yet.
    if file["computer"] and not _same_place(file, place):
        return Problem(_("You checked out {0} on {1}, in {2}. Check it in there, or undo that check-out."),
                       name, file["computer"], file["folder"])
    return None


def check_in_problem(file, user, base_version):
    """Return the Problem that keeps this user from saving a version, or None.

    Chatnext PLM lets a manager check in for the holder. From a CAD file that would replace
    the work of the holder unseen, so here only the holder may.
    """
    name = file["file_name"]
    if file["state"] == "Released":
        return Problem(_("{0} is Released. Revise it first."), name)
    if file["state"] != "Draft":
        return Problem(_("{0} is {1} and cannot be checked in."), name, file["state"])
    if not file["held_by"]:
        return Problem(_("{0} is not checked out. Check it out first."), name)
    if file["held_by"] != user:
        return _held_by_another(file)
    if file["version"] != base_version:
        return Problem(_("{0} is based on version {1}, but PLM has version {2}. Get the latest version first."),
                       name, base_version, file["version"])
    return None


def _held_by_another(file):
    if file["computer"]:
        return Problem(_("{0} is checked out by {1} on {2}."),
                       file["file_name"], file["holder"], file["computer"])
    return Problem(_("{0} is checked out by {1}."), file["file_name"], file["holder"])


def _same_place(one, other):
    return _place(one) == _place(other)


def _place(lock):
    folder = (lock["folder"] or "").replace("/", "\\").rstrip("\\")
    return lock["computer"].lower(), folder.lower()


def _text(value, longest):
    return isinstance(value, str) and 0 < len(value.strip()) and len(value) <= longest
