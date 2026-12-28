# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Check-outs with their computer and folder.

Chatnext PLM owns the lock itself. This app only remembers where the file is.
"""

import frappe
from frappe.utils import now_datetime

from chatnext_plm.cad.logic import locks
from chatnext_plm.cad.logic.problem import Problem, _
from chatnext_plm.cad.refusal import reason, refuse

DOCUMENT, FILE, LOCK = "PLM Document", "PLM CAD File", "PLM CAD Checkout"
SAVEPOINT = "plm_cad_lock"


def place(computer, folder):
    refuse(locks.place_problems(computer, folder), frappe._("Cannot check out"))
    return {"computer": computer.strip(), "folder": folder.strip()}


def each(names, action):
    """Run the action for every file. One refusal does not stop the others.

    Files are taken in one fixed order, so that two engineers with the same files do not
    wait for each other.
    """
    results = {name: _one(name, action) for name in sorted(set(names))}
    return [results[name] for name in names]


def take(cad, where):
    """Check a file out to the caller, or confirm the check-out the caller has in this place."""
    refuse_library_part(cad)
    document = _locked_document(cad)
    user, holder = frappe.session.user, document.checked_out_by
    stored = stored_place(document.name, holder)
    problem = locks.problem({
        "file_name": cad.file_name, "is_library": cad.is_library, "state": document.state, "held_by": holder,
        "holder": person(holder), "computer": stored.get("computer"), "folder": stored.get("folder"),
    }, user, where)
    refuse([problem] if problem else [], frappe._("Cannot check out"))
    if not holder:
        document.check_out()
    if not stored:
        remember(document.name, where)
    return {"document": document.name, "version": document.version or 0}


def stored_place(document, holder):
    """Where the holder has the file. Empty after a check-out in the browser."""
    stored = frappe.db.get_value(LOCK, {"document": document}, ["user", "computer", "folder"], as_dict=True)
    if not stored or stored.user != holder:
        return {}
    return {"computer": stored.computer, "folder": stored.folder}


def remember(document, where):
    """Store the place of a check-out that the caller has just taken."""
    lock = frappe.get_doc({"doctype": LOCK, "document": document, "user": frappe.session.user,
                           "checked_out_on": now_datetime(), **where})
    lock.insert(ignore_permissions=True)  # no role writes locks


def undo(cad):
    refuse_library_part(cad)
    document = _locked_document(cad)
    document.undo_check_out()
    return {"document": document.name, "version": document.version or 0}


def refuse_library_part(cad):
    if cad.is_library:
        refuse([Problem(_("{0} is a library part. It cannot be checked out."), cad.file_name)],
               frappe._("Library part"))


def forget_ended(doc, method=None):
    """PLM Document on_update: the place goes when its check-out ends, wherever that happened."""
    stored = frappe.db.get_value(LOCK, {"document": doc.name}, ["name", "user"], as_dict=True)
    if stored and stored.user != doc.checked_out_by:
        frappe.db.delete(LOCK, {"name": stored.name})


def readable_file(name):
    """The CAD file, or a refusal that does not tell a hidden file from one that does not exist."""
    cad = frappe.get_doc(FILE, name) if frappe.db.exists(FILE, name) else None
    if not cad or not frappe.has_permission(FILE, "read", cad):
        refuse([Problem(_("There is no CAD file {0}."), name)], frappe._("Not found"))
    return cad


def person(user):
    return user and (frappe.db.get_value("User", user, "full_name") or user)


def _locked_document(cad):
    # Locked before it is looked at, so that two engineers cannot both find it free.
    return frappe.get_doc(DOCUMENT, cad.document, for_update=True)


def _one(name, action):
    frappe.db.savepoint(SAVEPOINT)
    frappe.flags.error_message = None  # it may hold the reason of the file before
    try:
        return {"cad_file": name, "ok": True, "message": None, **action(readable_file(name))}
    except (frappe.ValidationError, frappe.PermissionError) as e:
        frappe.db.rollback(save_point=SAVEPOINT)  # gate: ok - only this file, not the request
        frappe.clear_last_message()  # the answer carries it, per file
        return {"cad_file": name, "ok": False, "message": reason(e)}
