# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The records behind scripts/flow_check.py, and what its clicks must have changed.

Run by scripts/bench_check.sh on a throwaway site. Each run of the flow releases one
change order, so it cannot be repeated on the same site.
"""
import os

import frappe

from chatnext_plm.bench_check import _expect, _named, _part, _release_part, _throwaway_only

USERS = {"approver": "PLM Approver", "manager": "PLM Manager", "supplier": "PLM Supplier",
         "engineer": "PLM Engineer", "doccontrol": "PLM Document Controller",
         "planner": "PLM Planner", "viewer": "PLM Viewer",
         "quality": "PLM Quality Manager", "admin": "PLM Administrator"}
CHANGE = "Gate flow change"


def email(who):
    return "gate-%s@example.com" % who


def setup():
    """One user per persona, a shared part, and a change order and a change request to decide.

    page_shots.py opens the newest record of each kind, so the change comes last: its Draft
    revision is the one the pages for editing a part are for.
    """
    _throwaway_only()
    for who, role in USERS.items():
        _user(who, role)
    _part("Gate draft part")  # on no change order, so page_shots.py can open the form for one
    shared = _release_part(_part("Gate shared part"))
    _release_part(_part("Gate hidden part"))
    frappe.get_doc({"doctype": "PLM Supplier Share", "item_revision": shared.name,
                    "user": email("supplier")}).insert()
    _submitted_request(shared.name)
    _submitted_change()
    frappe.db.commit()


def released():
    """The clicks released the change, and ERPNext has the new revision."""
    _throwaway_only()
    eco = frappe.get_doc("PLM ECO", _named("PLM ECO", title=CHANGE))
    _expect(eco.state == "Released", "The change order is %s" % eco.state)
    deciders = [(row.decision, row.user) for row in eco.approvals]
    _expect(deciders == [("Approved", email("approver"))], "Wrong approvals: %s" % deciders)
    row, = eco.affected_items
    old = frappe.get_doc("PLM Item Revision", row.item_revision_from)
    new = frappe.get_doc("PLM Item Revision", row.item_revision_to)
    _expect((old.state, new.state) == ("Obsolete", "Released"),
            "The revisions are %s and %s" % (old.state, new.state))
    _expect(new.sync_status == "Synced", "%s is %s: %s" % (new.name, new.sync_status, new.sync_error))
    item = frappe.db.get_value("Item", new.erpnext_item, ["plm_item_revision", "plm_revision_label"])
    _expect(tuple(item) == (new.name, new.revision), "The ERPNext Item still shows %s" % (item,))


def _user(who, role):
    # The password comes from the script's environment, so it is in no file or command line.
    frappe.get_doc({"doctype": "User", "email": email(who), "first_name": "Gate " + who,
                    "new_password": os.environ["FLOW_PASSWORD"], "send_welcome_email": 0,
                    "roles": [{"role": role}]}).insert()


def _submitted_request(revision):
    from frappe.model.workflow import apply_workflow

    request = frappe.get_doc({
        "doctype": "PLM ECR", "title": "Gate change request", "source_type": "Quality",
        "source_ref_doctype": "PLM Item Revision", "source_ref_name": revision,
        "problem_statement": "Bench check", "proposed_solution": "Bench check"}).insert()
    apply_workflow(request, "Submit for Review")


def _submitted_change():
    from frappe.model.workflow import apply_workflow

    from chatnext_plm.chatnext_plm.doctype.plm_item_revision.plm_item_revision import new_revision

    old = _release_part(_part("Gate changed part"))
    eco_type = frappe.get_doc({"doctype": "PLM ECO Type", "type_name": "Gate change",
                               "requires_impact_analysis": 0, "auto_release": 0,
                               "approver_roles": [{"role": "PLM Approver"}]}).insert()
    eco = frappe.get_doc({
        "doctype": "PLM ECO", "title": CHANGE, "eco_type": eco_type.name, "reason": "Bench check",
        "affected_items": [{"item_revision_from": old.name,
                            "item_revision_to": new_revision(old.name),
                            "disposition_of_stock": "Use as is"}]}).insert()
    apply_workflow(eco, "Submit for Approval")
