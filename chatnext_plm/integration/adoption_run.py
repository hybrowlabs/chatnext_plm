# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Adopt a whole ERPNext catalogue in one background job.

The job commits after each batch. A run that stopped half way is started again as a
new run: its plan leaves out what PLM already has.
"""

import frappe
from frappe.utils.csvutils import build_csv_response, to_csv

from chatnext_plm.api.guard import json_list, whole_number
from chatnext_plm.integration import adopt
from chatnext_plm.logic import adoption

RUN = "PLM Adoption Run"
JOB = "chatnext_plm.integration.adoption_run.execute"
ACTIVE = ("Queued", "Running")
BATCH = 100
TIMEOUT = 4 * 60 * 60
#: Skipped records listed in the preview for each cause; the CSV has all of them.
EXAMPLES = 3


@frappe.whitelist()
def preview(item_groups=None, include_subgroups=0):
    """Count what a run would adopt and skip. Writes nothing."""
    adopt.check_allowed()
    plan = adopt.make_plan(_groups(item_groups, include_subgroups))
    return dict(adoption.summarize(plan), reasons=adoption.count_causes(plan["skipped"]),
                skipped_rows=adoption.examples(plan["skipped"], EXAMPLES))


@frappe.whitelist()
def download_skipped(item_groups=None, include_subgroups=0):
    """CSV of every record that a run would skip, with the reason and what to correct."""
    adopt.check_allowed()
    plan = adopt.make_plan(_groups(item_groups, include_subgroups))
    build_csv_response(adoption.skipped_table(plan["skipped"]), "plm-adoption-skipped")


@frappe.whitelist(methods=["POST"])
def start(item_groups=None, include_subgroups=0):
    """Adopt everything selected in the background. Returns the name of the run."""
    adopt.check_allowed()
    groups, include_subgroups = _groups(item_groups, 0), whole_number(include_subgroups or 0)
    adopt.check_not_running()
    # No job is active, so the worker of these was stopped.
    for name in frappe.get_all(RUN, filters={"status": ["in", list(ACTIVE)]}, pluck="name"):
        frappe.db.set_value(RUN, name, "status", "Stopped")
    run = frappe.get_doc({
        "doctype": RUN, "status": "Queued", "item_groups": "\n".join(groups),
        "include_subgroups": include_subgroups}).insert(ignore_permissions=True)
    frappe.enqueue(JOB, queue="long", timeout=TIMEOUT, job_id=adopt.JOB_ID, deduplicate=True,
                   enqueue_after_commit=True, name=run.name)
    return run.name


def execute(name):
    """The background job of one run."""
    run = frappe.get_doc(RUN, name, for_update=True)
    if run.status != "Queued":
        return
    _save(run, status="Running", started_on=frappe.utils.now_datetime())
    try:
        with adopt.adopting():
            _adopt_all(run)
    except Exception as error:
        frappe.db.rollback()  # gate: ok - a job of its own; finished batches are committed
        frappe.log_error(title="PLM adoption stopped", reference_doctype=RUN, reference_name=name)
        _save(run, status="Stopped", message=str(error)[:500] or type(error).__name__)
        raise


def _adopt_all(run):
    plan = adopt.make_plan(_groups((run.item_groups or "").splitlines(), run.include_subgroups))
    _save(run, parts_total=len(plan["revisions"]), boms_total=len(plan["boms"]))
    # Parts first: a BOM needs the revisions of its components.
    refused = _in_batches(run, "parts", plan["revisions"], adopt.adopt_parts)
    refused += _in_batches(run, "boms", plan["boms"], adopt.adopt_boms)
    skipped = refused + plan["skipped"]
    _save(run, status="Completed", finished_on=frappe.utils.now_datetime(), progress=100,
          skipped=len(skipped), skipped_file=_attach(run, skipped) if skipped else None)


def _in_batches(run, kind, records, adopt_batch):
    refused, earlier = [], run.parts_total if kind == "boms" else 0
    total = run.parts_total + run.boms_total
    for start_at in range(0, len(records), BATCH):
        batch = records[start_at:start_at + BATCH]
        refused += adopt_batch(batch)
        done = start_at + len(batch)
        _save(run, **{kind + "_adopted": done - len(refused), "progress": 100 * (earlier + done) / total})
    return refused


def _save(run, **values):
    """Keep the finished batch, and refresh the run for whoever has it open."""
    run.db_set(values, notify=True, commit=True)


def _attach(run, skipped):
    return frappe.get_doc({
        "doctype": "File", "file_name": "%s-skipped.csv" % run.name, "is_private": 1,
        "attached_to_doctype": RUN, "attached_to_name": run.name, "attached_to_field": "skipped_file",
        "content": to_csv(adoption.skipped_table(skipped))}).insert(ignore_permissions=True).file_url


def _groups(item_groups, include_subgroups):
    """``item_groups`` is a list, or the JSON of one from the browser."""
    groups = set(json_list(item_groups or "[]", str))
    if whole_number(include_subgroups or 0):
        for group in list(groups):
            groups.update(frappe.db.get_descendants("Item Group", group))
    return sorted(groups)
