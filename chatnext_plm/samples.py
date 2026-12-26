# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Sample data: the mark on it, loading it, and removing it without touching company records."""

import frappe
from frappe import _
from frappe.utils import cint

from chatnext_plm.chatnext_plm import practice
from chatnext_plm.demo import synthetic
from chatnext_plm.integration import item_files, triggers
from chatnext_plm.integration.guards import SYNC_FLAG
from chatnext_plm.logic import samples as logic

ECO, REVISION, BOM, DOCUMENT = "PLM ECO", "PLM Item Revision", "PLM BOM", "PLM Document"
DOCTYPES = (ECO, BOM, REVISION, DOCUMENT, "PLM ECO Type")
#: Where a sample can name a company record: (sample, table with the field, field, what it names).
CONTENTS = (
    (ECO, ECO, "source_ecr", "PLM ECR"),
    (ECO, "PLM ECO Item", "item_revision_from", REVISION),
    (ECO, "PLM ECO Item", "item_revision_to", REVISION),
    (ECO, "PLM ECO Item", "bom_from", BOM),
    (ECO, "PLM ECO Item", "bom_to", BOM),
    (BOM, BOM, "item_revision", REVISION),
    (BOM, BOM, "eco", ECO),
    (BOM, BOM, "source_bom", BOM),
    (BOM, "PLM BOM Line", "component", None),  # the line's component_type says what
    (REVISION, REVISION, "previous_revision", REVISION),
    (REVISION, REVISION, "eco", ECO),
    (REVISION, "PLM Document Link", "document", DOCUMENT),
    (DOCUMENT, DOCUMENT, "supersedes", DOCUMENT),
)
LOGS = {"PLM Sync Log": "source", "PLM Document Download Log": "document"}
#: Frappe and ERPNext make these themselves, and nobody loses work with them.
AUTOMATIC = ("Bin", "BOM Update Log", "BOM Update Batch", "Workflow Action")


def protect_mark(doc, method=None):
    """doc_events ``before_validate``: a request can neither mark a record nor remove the mark.

    The loader marks what it adds, and practice mode what somebody makes from it."""
    if frappe.flags.get(synthetic.LOADING):
        return
    before = doc.get_doc_before_save()
    stored = cint(before.get(synthetic.MARK)) if before else 0
    if cint(doc.get(synthetic.MARK)) == stored:
        if not before and practice.starts_as_sample(doc):
            doc.set(synthetic.MARK, 1)
    else:
        frappe.throw(_("Only Load sample data can mark a record as sample data."), frappe.PermissionError)


def _marked(doctype, **filters):
    return frappe.get_all(doctype, filters=dict(filters, **{synthetic.MARK: 1}), pluck="name")


def status():
    """What is loaded, and how many parts of its own the company already has."""
    own = frappe.get_all(REVISION, filters={synthetic.MARK: 0}, pluck="part_number", distinct=True)
    return {"sample_records": sum(len(_marked(doctype)) for doctype in DOCTYPES), "own_parts": len(set(own))}


def load():
    """Add the sample records that are missing, and send the Released ones to ERPNext."""
    data = synthetic.build_dataset()
    _refuse_taken_names(data)
    created = synthetic.load(frappe, data)
    created["3D models"] = synthetic.attach_models(frappe, data)
    waiting = {"state": "Released", "sync_status": "Not Synced"}
    triggers.queue_release_sync(items=_marked(REVISION, **waiting), boms=_marked(BOM, **waiting))
    return created


def _refuse_taken_names(data):
    names = {doctype: [record["name"] for record in records] for doctype, records in data.items()}
    names["PLM Document"] += [synthetic.model_number(bom["item_revision"]) for bom in data[BOM]]
    for doctype, wanted in names.items():
        taken = frappe.get_all(doctype, limit=1, pluck="name", filters={
            "name": ["in", wanted], synthetic.MARK: 0})
        if taken:
            frappe.throw(_("{0} {1} already exists and is not sample data, so the sample data was not loaded.")
                         .format(_(doctype), taken[0]))
    numbers = sorted({record["part_number"] for record in data[REVISION]})
    linked = frappe.get_all(REVISION, filters={"erpnext_item": ["in", numbers], synthetic.MARK: 1},
                            pluck="erpnext_item")
    taken = [item for item in frappe.get_all("Item", filters={"name": ["in", numbers]}, pluck="name")
             if item not in linked]
    if taken:
        frappe.throw(_("ERPNext already has an Item {0} that is not sample data, so the sample data was not "
                       "loaded.").format(taken[0]))


def _sample_records():
    """The marked records, and the ERPNext records that the sync made from them.

    Those are read from the PLM side: only the sync writes these fields.
    """
    records = {(doctype, name) for doctype in DOCTYPES for name in _marked(doctype)}
    for doctype, field, target in ((REVISION, "erpnext_item", "Item"), (BOM, "erpnext_bom", "BOM")):
        names = frappe.get_all(doctype, filters={synthetic.MARK: 1, field: ["is", "set"]}, pluck=field)
        records |= {(target, name) for name in names if frappe.db.exists(target, name)}
    return records


def _uses(records):
    """{record: the records that link to it, or were attached to it by a person}."""
    from frappe.model.dynamic_links import get_dynamic_link_map
    from frappe.model.rename_doc import get_link_fields

    ignored = {*frappe.get_hooks("ignore_links_on_delete"), *AUTOMATIC}
    uses = {}
    for doctype in sorted({doctype for doctype, name in records}):
        names = [name for other, name in records if other == doctype]
        fields = [(row["parent"], row["fieldname"], {}) for row in get_link_fields(doctype)]
        fields += [(row.parent, row.fieldname, {row.options: doctype})
                   for row in get_dynamic_link_map().get(doctype, [])]
        for parent, field, extra in fields:
            for name, user in _links(parent, field, names, extra):
                if user[0] not in ignored and user != (doctype, name):
                    uses.setdefault((doctype, name), []).append(user)
        for name, file in _added_files(doctype, names):
            uses.setdefault((doctype, name), []).append(("File", file))
    return uses


def _company_contents(records):
    """{sample record: the company records it names}. People can edit a Draft sample, and it stays marked."""
    contents = {}
    for doctype, table, field, target in CONTENTS:
        names = [name for other, name in records if other == doctype]
        holder = "name" if table == doctype else "parent"
        filters = {holder: ["in", names]} if table == doctype else {"parenttype": doctype, holder: ["in", names]}
        for row in frappe.get_all(table, filters=dict(filters, **{field: ["is", "set"]}),
                                  fields=[holder, field] + ([] if target else ["component_type"])):
            named = (target or row.component_type or REVISION, row[field])
            if named not in records:
                contents.setdefault((doctype, row[holder]), []).append(named)
    return contents


def _added_files(doctype, names):
    """(record, File) for each file a person attached."""
    files = frappe.get_all("File", fields=["name", "file_url", "attached_to_name", "attached_to_field"],
                           filters={"attached_to_doctype": doctype, "attached_to_name": ["in", names]})
    # A check-in makes Frappe attach the loader's file a second time, without the mark.
    ours = {file.file_url for file in files
            if file.attached_to_field in (synthetic.FILE_MARK, item_files.MARKER)}
    return [(file.attached_to_name, file.name) for file in files if file.file_url not in ours]


def _links(parent, field, names, extra):
    """(linked name, (doctype, name) of the record that holds the link)."""
    try:
        meta = frappe.get_meta(parent)
    except frappe.DoesNotExistError:
        frappe.clear_last_message()  # left behind by an app that was removed
        return []
    if meta.issingle:
        values = frappe.db.get_singles_dict(parent)
        matches = values.get(field) in names and all(values.get(key) == value for key, value in extra.items())
        return [(values.get(field), (parent, parent))] if matches else []
    owner = ["parenttype", "parent"] if meta.istable else []
    rows = frappe.get_all(parent, filters=dict(extra, **{field: ["in", names]}), fields=["name", field, *owner])
    return [(row[field], (row.parenttype, row.parent) if owner else (parent, row.name)) for row in rows]


def _plan():
    records = _sample_records()
    uses = _uses(records)
    contents = _company_contents(records)
    kept = logic.kept(records, uses, contents)
    going = records - set(kept)
    return logic.removal_order(going, uses), kept, contents


def _report(going, kept, contents):
    counts = {}
    for doctype, name in going:
        counts[doctype] = counts.get(doctype, 0) + 1
    return {"removed": counts, "kept": [
        {"doctype": record[0], "name": record[1], "used_by_doctype": user[0], "used_by": user[1],
         "reason": _reason(user, user in contents.get(record, ()))} for record, user in sorted(kept.items())]}


def _reason(user, inside):
    doctype, name = user
    if inside:
        return _("It contains your record {0} {1}").format(_(doctype), name)
    if doctype == "File":
        return _("A file was added to it: {0}").format(frappe.db.get_value("File", name, "file_name") or name)
    return _("{0} {1} uses it").format(_(doctype), name)


def preview_removal():
    """What remove() would delete and keep. Changes nothing."""
    return _report(*_plan())


def remove():
    """Delete the sample records that nothing else uses. All of them go, or on an error none."""
    from frappe.workflow.doctype.workflow_action.workflow_action import clear_workflow_actions

    _wait_for_sync()
    going, kept, contents = _plan()
    before = frappe.flags.get(SYNC_FLAG)
    # The guards on Item and BOM leave the sync's own changes alone; this is one of them.
    frappe.flags[SYNC_FLAG] = True
    try:
        for doctype, name in going:
            if doctype == "BOM":
                _cancel(name)
        for doctype, name in going:
            # force: samples link to each other. _plan() has already looked for every other link.
            # The rules in on_trash are for company records; ERPNext's own clean-up has to run.
            frappe.delete_doc(doctype, name, force=True, ignore_permissions=True, delete_permanently=True,
                              ignore_on_trash=doctype in DOCTYPES)
        for doctype, name in going:
            clear_workflow_actions(doctype, name)
    finally:
        frappe.flags[SYNC_FLAG] = before
    for log, field in LOGS.items():
        names = [name for doctype, name in going if doctype in DOCTYPES]
        frappe.db.delete(log, {field: ["in", names or [""]]})
    return _report(going, kept, contents)


def _wait_for_sync():
    """Hold the samples, so that the sync cannot make an Item or BOM that the plan does not know.

    ``sync_jobs.run_one`` locks the same row: this waits for a record that is being synced, and
    the sync skips the records that are gone when it gets there.
    """
    names = {doctype: _marked(doctype) for doctype in (REVISION, BOM)}
    # A new transaction, to see what the sync has written. The request has changed nothing yet.
    frappe.db.commit()  # gate: ok - nothing is written before this
    for doctype, samples in names.items():
        if samples:
            frappe.db.get_values(doctype, {"name": ["in", samples]}, "name", for_update=True)


def _cancel(name):
    bom = frappe.get_doc("BOM", name)
    if bom.docstatus.is_submitted():
        bom.flags.ignore_permissions = True
        bom.cancel()
