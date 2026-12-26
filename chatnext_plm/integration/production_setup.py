# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Make an ERPNext BOM with the production settings of the one it replaces."""

import frappe
from frappe import _

from chatnext_plm.logic import production_setup
from chatnext_plm.logic.bom_types import key

SAVEPOINT = "plm_production_setup"
#: What make() left out.
OPTIONAL = "routing and secondary items"
EVERYTHING = "operations and other production settings"


def source(item, bom):
    """The ERPNext BOM whose production settings the next one for this PLM BOM takes, or None.

    The one that was linked before, if somebody cancelled it. Otherwise the latest one of the same
    type and plant: it may have lost its flags already, so those do not count.
    """
    if bom.get("erpnext_bom") and frappe.db.exists("BOM", bom.erpnext_bom):
        return bom.erpnext_bom
    for erp in frappe.get_all("BOM", filters={"item": item, "docstatus": 1, "plm_bom": ["is", "set"]},
                              fields=["name", "plm_bom"], order_by="creation desc"):
        other = frappe.db.get_value("PLM BOM", erp.plm_bom, ["bom_type", "plant"], as_dict=True)
        if key(other or {}) == key(bom):
            return erp.name
    return None


def make(payload, source_name):
    """Submit the new ERPNext BOM. Returns it, and what was left out of it with the reason, or None.

    The settings may be out of date, for example a disabled routing. That must not keep a
    released BOM out of ERPNext, so what ERPNext refuses is left out: first the routing and the
    secondary items, then everything.
    """
    if not source_name:
        return _submit(payload), None
    old = frappe.copy_doc(frappe.get_doc("BOM", source_name)).as_dict()
    reason = production_setup.problem(old) or _other_company(payload, old)
    if reason:
        return _submit(payload), (EVERYTHING, reason)
    full = production_setup.carry(payload, old, _is_per_batch)
    doc, reason = _try(full)
    if doc:
        return doc, None
    doc, second_reason = _try(production_setup.without_optional(full))
    if doc:
        return doc, (OPTIONAL, reason)
    return _submit(payload), (EVERYTHING, second_reason)


def _try(payload):
    """(the submitted BOM, None), or undo its writes and return (None, why ERPNext refused it)."""
    messages = list(frappe.get_message_log())
    frappe.db.savepoint(SAVEPOINT)
    try:
        return _submit(payload), None
    except frappe.ValidationError as error:
        frappe.db.rollback(save_point=SAVEPOINT)  # gate: ok - rolls back to the savepoint only
        frappe.local.message_log = messages
        return None, frappe.utils.strip_html(str(error)) or type(error).__name__


def _other_company(payload, old):
    """Warehouses and rates of one company do not fit another."""
    company = payload.get("company") or frappe.defaults.get_user_default("Company")
    if company and old.get("company") != company:
        return "It belongs to the company %s." % old.get("company")
    return None


def _submit(payload):
    doc = frappe.get_doc(dict(payload, doctype="BOM"))
    doc.insert(ignore_permissions=True)
    doc.submit()
    return doc


def _is_per_batch(operation):
    return bool(operation and frappe.db.get_value("Operation", operation, "create_job_card_based_on_batch_size"))
