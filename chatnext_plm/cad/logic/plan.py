# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The action and the choices for one local file."""

from chatnext_plm.cad.logic import locks
from chatnext_plm.cad.logic.problem import Problem, _

SAVE = ["check_in", "keep_checked_out"]
CHOICES = [*SAVE, "leave"]


def problems(files):
    """The form of the list that the plan is made from."""
    if all(_is_file(entry) for entry in files):
        return []
    return [Problem(_("A file in this plan is described in a wrong way."))]


def action(entry, known, user):
    """Return (action, choices, problems). `known` is the status of the file in PLM."""
    name = entry["file_name"]
    if not known["known"]:
        return "register", SAVE, []
    if not known["readable"]:
        return "refused", [], [Problem(_("You may not see {0} in PLM."), name)]
    if known["is_library"]:
        return "unchanged", [], []
    lock = known["lock"] or {}
    # Files that only came along with an assembly are not a reason to stop.
    changed = not entry.get("sha256") or entry["sha256"].lower() != known["sha256"]
    if not changed:
        return "unchanged", CHOICES if lock.get("mine") else [], []
    problem = locks.check_in_problem({
        "file_name": name, "state": known["state"], "version": known["version"],
        "held_by": lock.get("user"), "holder": lock.get("name"), "computer": lock.get("computer"),
    }, user, entry.get("base_version") or 0)
    return ("refused", [], [problem]) if problem else ("check_in", CHOICES, [])


def _is_file(entry):
    children, version = entry.get("children") or [], entry.get("base_version")
    return (isinstance(entry.get("file_name"), str) and isinstance(entry.get("sha256"), (str, type(None)))
            and (version is None or type(version) is int)
            and isinstance(entry.get("properties", {}), dict) and isinstance(children, list)
            and all(isinstance(child, dict) and isinstance(child.get("file_name"), str) for child in children))
