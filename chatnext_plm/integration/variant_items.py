# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Variant Items keep their PLM values when their template is saved (docs/03 section 3).

ERPNext then copies fields of the template to every variant, by default also the Item Group, the
weight and Disabled. In PLM a variant is a part of its own, with its own values and state.
"""

import frappe

from chatnext_plm.logic import sync as plan

#: The template Item being saved: ERPNext saves its variants before that save ends.
TEMPLATE_FLAG = "plm_saving_template"
#: With more than 30 variants ERPNext saves them in this job instead.
COPY_JOB = "erpnext.stock.doctype.item.item.update_variants"


def before_validate(doc, method=None):
    if doc.get("has_variants"):
        frappe.flags[TEMPLATE_FLAG] = doc.get("name")
    elif _is_copy(doc):
        _keep_plm_values(doc)


def on_update(doc, method=None):
    """Runs after ERPNext's own on_update, which saves the variants."""
    if doc.get("has_variants"):
        frappe.flags[TEMPLATE_FLAG] = None


def copy_template(item, values):
    """Give a new variant Item what ERPNext's own "Create Variant" takes from the template.

    Which fields those are is set in Item Variant Settings. ``values``, the plan of the sync, wins.
    """
    from erpnext.controllers.item_variant import copy_attributes_to_variant

    template = frappe.get_doc("Item", values["variant_of"])
    copy_attributes_to_variant(template, item)
    if template.stock_uom != values["stock_uom"]:
        # These units, and their factors, belong to the stock unit of the template.
        item.update({"uoms": [], "sales_uom": None, "purchase_uom": None})
    item.update(values)


def _is_copy(doc):
    """True while ERPNext saves a variant because its template was saved."""
    if not doc.get("variant_of") or doc.is_new():
        return False
    job = getattr(frappe.local, "job", None)
    return frappe.flags.get(TEMPLATE_FLAG) == doc.variant_of or bool(job and job.get("method") == COPY_JOB)


def _keep_plm_values(doc):
    before = doc.get_doc_before_save()
    revision = before and before.get("plm_item_revision")
    if not revision:
        return  # PLM does not manage this variant
    fields = plan.PLM_CONTROLLED_ITEM_FIELDS
    if frappe.db.get_value("PLM Item Revision", revision, "mass_kg"):
        fields += plan.WEIGHT_FIELDS  # a part without a mass says nothing about the weight
    for field in fields:
        doc.set(field, before.get(field))
    if before.get("plm_lifecycle_state") == "Obsolete":
        doc.set("reorder_levels", before.get("reorder_levels"))  # integration/reorder.py stopped them
