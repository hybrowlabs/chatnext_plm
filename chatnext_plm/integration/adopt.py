# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Whitelisted API to adopt existing ERPNext Items and BOMs into PLM."""

from contextlib import contextmanager

import frappe
from frappe import _
from frappe.utils.background_jobs import is_job_enqueued

from chatnext_plm.api.guard import require_names, whole_number
from chatnext_plm.integration.guards import SYNC_FLAG
from chatnext_plm.logic import adoption
from chatnext_plm.logic.revision_record import variant_view
from chatnext_plm.permissions_matrix import ADMIN, MANAGER

ADOPT_FLAG = "plm_adopting"
SAVEPOINT = "plm_adopt_record"
#: One id for every background run, so that two can never be queued together.
JOB_ID = "plm_adopt_catalogue"


def _refusal(create, rec):
    """Create a record and return None, or undo only its own writes and return why it was refused."""
    messages = frappe.get_message_log()
    frappe.db.savepoint(SAVEPOINT)
    try:
        create(rec)
    except (frappe.ValidationError, frappe.NameError, frappe.db.DataError) as error:
        frappe.db.rollback(save_point=SAVEPOINT)  # gate: ok - rolls back to the savepoint only
        frappe.local.message_log = messages  # the reason is listed with the skipped records instead
        return frappe.utils.strip_html(str(error)) or type(error).__name__


def _adopt_part(rec):
    # The plan counts on the template, but PLM may have refused it since.
    if rec.get("variant_of") and not frappe.db.exists(
            "PLM Item Revision", {"part_number": rec["variant_of"], "state": "Released"}):
        frappe.throw(_("Its template {0} is not Released in PLM.").format(rec["variant_of"]))
    # Frappe only accepts a new document in the workflow's first state,
    # so the adopted state is written after the insert.
    doc = frappe.get_doc(dict(rec, doctype="PLM Item Revision", state="Draft"))
    doc.insert(ignore_permissions=True)
    values = {"state": rec["state"]}
    if rec["state"] == "Released":
        values["released_on"] = frappe.utils.now_datetime()
    frappe.db.set_value("PLM Item Revision", doc.name, values, update_modified=False)
    frappe.db.set_value("Item", rec["erpnext_item"], {
        "plm_item_revision": doc.name, "plm_revision_label": rec["revision"],
        "plm_lifecycle_state": rec["state"]}, update_modified=False)


def _adopt_bom(rec):
    doc = frappe.get_doc(dict(rec, doctype="PLM BOM"))
    doc.insert(ignore_permissions=True)
    label = frappe.db.get_value("PLM Item Revision", rec["item_revision"], "revision")
    frappe.db.set_value("BOM", rec["erpnext_bom"], {"plm_bom": doc.name, "plm_revision_label": label},
                        update_modified=False)
    if any(line.get("is_phantom") for line in rec["lines"]):
        # The daily check compares this mark with the PLM line.
        frappe.db.set_value("BOM Item", {"parent": rec["erpnext_bom"], "parenttype": "BOM", "is_phantom_item": 1},
                            "plm_is_phantom", 1, update_modified=False)


def adopt_records(records, create, doctype, source):
    """Create every record PLM accepts. Returns the skipped rows of the others."""
    refused = []
    for rec in records:
        reason = _refusal(create, rec)
        if reason:
            refused.append(adoption.skip(doctype, rec[source], "refused", reason))
    return refused


def adopt_parts(records):
    return adopt_records(records, _adopt_part, "Item", "erpnext_item")


def adopt_boms(records):
    return adopt_records(records, _adopt_bom, "BOM", "erpnext_bom")


@contextmanager
def adopting():
    """Existing records keep their state, and nothing is synced or announced as new."""
    frappe.flags[ADOPT_FLAG] = frappe.flags[SYNC_FLAG] = True
    try:
        yield
    finally:
        frappe.flags[ADOPT_FLAG] = frappe.flags[SYNC_FLAG] = False


def check_allowed():
    if not ({MANAGER, ADMIN, "System Manager"} & set(frappe.get_roles())):
        frappe.throw(_("Not permitted"), frappe.PermissionError)


def check_not_running():
    if is_job_enqueued(JOB_ID):
        frappe.throw(_("Another adoption is still running. Wait until it is finished."))


def make_plan(item_groups=(), limit=None):
    """Plan the adoption of the Items directly in these groups, or of all Items."""
    # Every matching Item is read so that a repeat run can move past the
    # ones already adopted; ``limit`` caps the new revisions per run.
    filters = {"item_group": ["in", list(item_groups)]} if item_groups else {}
    items = frappe.get_all("Item", filters=filters, order_by="name",
                           fields=["item_code", "item_name", "description", "item_group", "stock_uom",
                                   "disabled", "has_variants", "variant_of", "plm_item_revision"])
    codes = [i["item_code"] for i in items]
    attributes = _attributes([i["item_code"] for i in items if i.get("has_variants") or i.get("variant_of")])
    for item in items:
        item["attributes"] = attributes.get(item["item_code"])
    boms = frappe.get_all("BOM", filters={"item": ["in", codes], "docstatus": 1},
                          fields=["name", "item", "quantity", "is_active", "is_default",
                                  "docstatus", "plm_bom"]) if codes else []
    lines = {}
    for line in frappe.get_all(
            "BOM Item", order_by="idx", fields=["parent", "item_code", "qty", "uom", "is_phantom_item"],
            filters={"parent": ["in", [b["name"] for b in boms if not b.get("plm_bom")] or [""]],
                     "parenttype": "BOM"}):
        lines.setdefault(line["parent"], []).append(line)
    for b in boms:
        b["items"] = lines.get(b["name"], [])

    # Components and templates may already be managed even when they are outside ``item_groups``.
    wanted = sorted({*codes, *(l["item_code"] for b in boms for l in b["items"]),
                     *(i["variant_of"] for i in items if i.get("variant_of"))})
    revisions = frappe.get_all(
        "PLM Item Revision", filters={"erpnext_item": ["in", wanted]},
        fields=["name", "erpnext_item", "state", "part_number", "is_template",
                "attributes"]) if wanted else []
    # A Released revision wins over drafts and obsolete ones.
    current = {r.erpnext_item: r for r in sorted(revisions, key=lambda r: (r.state == "Released", r.name))}
    linked = {code: r.name for code, r in current.items()}
    templates = {i["variant_of"]: variant_view(current[i["variant_of"]])
                 for i in items if i.get("variant_of") in current}
    return adoption.plan_adoption(
        items, boms, linked_items=linked, limit=limit, templates=templates,
        existing_parts=frappe.get_all("PLM Item Revision", pluck="part_number"),
        revisions_with_bom=frappe.get_all("PLM BOM", pluck="item_revision"))


def _attributes(codes):
    """{Item code: its attribute rows} of templates and variants."""
    rows = frappe.get_all("Item Variant Attribute", order_by="idx", fields=["parent", "attribute", "attribute_value"],
                          filters={"parent": ["in", codes], "parenttype": "Item"}) if codes else []
    found = {}
    for row in rows:
        found.setdefault(row["parent"], []).append(row)
    return found


@frappe.whitelist(methods=["POST"])
def adopt_existing(dry_run=1, item_group=None, limit=500):
    """Preview (default) or adopt a limited number of Items at once. PLM Manager / Administrator only.

    ``adoption_run.start`` adopts a whole catalogue in the background.
    """
    check_allowed()
    dry_run, limit = whole_number(dry_run), min(whole_number(limit), 2000)
    if item_group:
        require_names(item_group)
    plan = make_plan([item_group] if item_group else (), limit=limit)
    if dry_run:
        return dict(adoption.summarize(plan), dry_run=dry_run, skipped_rows=plan["skipped"])

    check_not_running()
    with adopting():
        parts = adopt_parts(plan["revisions"])
        boms = adopt_boms(plan["boms"])
    skipped = parts + boms + plan["skipped"]
    return {"revisions": len(plan["revisions"]) - len(parts), "boms": len(plan["boms"]) - len(boms),
            "skipped": len(skipped), "dry_run": dry_run, "skipped_rows": skipped}
