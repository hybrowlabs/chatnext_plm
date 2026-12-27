# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""An engineer asks the holder of a file to check it in."""

from html import escape

import frappe

from chatnext_plm.cad.integration import checkout
from chatnext_plm.cad.logic.problem import Problem, _
from chatnext_plm.cad.refusal import refuse

DOCUMENT, NOTIFICATION = "PLM Document", "Notification Log"
LONGEST_MESSAGE = 500


def ask(cad, message):
    """Notify the holder once per check-out. Return False when the caller has asked already."""
    checkout.refuse_library_part(cad)
    # The lock makes a second request wait, so that it finds the first one.
    document = frappe.get_doc(DOCUMENT, cad.document, for_update=True)
    user, holder = frappe.session.user, document.checked_out_by
    problem = _problem(cad.file_name, user, holder, message)
    refuse([problem] if problem else [], frappe._("Cannot ask for a check-in"))
    about = {"document_type": DOCUMENT, "document_name": document.name, "from_user": user, "for_user": holder}
    asked = frappe.db.get_value(
        NOTIFICATION, {**about, "type": "Alert", "creation": [">=", document.checked_out_on]}, "name",
        for_update=True)
    if asked:
        return False
    subject = frappe._("{0} asks you to check in {1}").format(
        *(f"<b>{escape(value)}</b>" for value in (checkout.person(user), cad.file_name)))
    notification = frappe.get_doc({"doctype": NOTIFICATION, "type": "Alert", "subject": subject,
                                   "email_content": escape(message or ""), **about})
    notification.insert(ignore_permissions=True)  # it belongs to the holder
    return True


def _problem(name, user, holder, message):
    if not isinstance(message, (str, type(None))) or len(message or "") > LONGEST_MESSAGE:
        return Problem(_("The message can have at most {0} characters."), LONGEST_MESSAGE)
    if not holder:
        return Problem(_("{0} is not checked out."), name)
    if holder == user:
        return Problem(_("You hold {0} yourself."), name)
    if not _gets_notifications(holder):
        return Problem(
            _("{0} gets no notifications. Speak to them, or ask a PLM Manager to undo the check-out."),
            checkout.person(holder))
    return None


def _gets_notifications(user):
    # Without a settings record Frappe takes notifications as on.
    wanted = frappe.db.get_value("Notification Settings", user, "enabled")
    return bool(frappe.db.get_value("User", user, "enabled")) and wanted in (None, 1)
