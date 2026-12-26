# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""One request becomes one job, and one job is stored completely or not at all."""

import frappe

from chatnext_plm.cad.integration import checkin
from chatnext_plm.cad.logic import manifest
from chatnext_plm.cad.logic.problem import Problem, _
from chatnext_plm.cad.refusal import reason, refuse

CHECKIN = "PLM CAD Check-in"
SAVEPOINT = "plm_cad_checkin"


def add(request_id, sent):
    """Queue a check-in. The same request again returns the first one."""
    title = frappe._("Cannot check in")
    refuse(manifest.request_problems(request_id), title)
    request_id = request_id.lower()
    job = _known(request_id)
    if not job:
        data, problems = manifest.clean(sent)
        refuse(problems, title)
        job = _insert(request_id, data)
    if job.owner != frappe.session.user:
        refuse([Problem(_("Send this check-in again with a new request ID."))], title)
    if job.status == "Queued":
        # Also when it is repeated: a worker that was stopped leaves its job behind.
        frappe.enqueue("chatnext_plm.cad.integration.checkin_queue.run", queue="long",
                       enqueue_after_commit=True, job_id=f"plm_cad_checkin_{job.name}", deduplicate=True,
                       checkin_name=job.name)
    return _summary(job)


def answer(name):
    job = frappe.get_doc(CHECKIN, name) if frappe.db.exists(CHECKIN, name) else None
    if not job or not frappe.has_permission(CHECKIN, "read", job):
        refuse([Problem(_("There is no check-in {0}."), name)], frappe._("Not found"))
    return _summary(job)


def _summary(job):
    result = frappe.parse_json(job.get("result") or "{}")
    return {"name": job.name, "status": job.status, "error": job.get("error") or None,
            "versions": result.get("versions", {}), "boms": result.get("boms", {}),
            "warnings": result.get("warnings", [])}


def run(checkin_name):
    """The background job."""
    job = frappe.get_doc(CHECKIN, checkin_name, for_update=True)
    if job.status != "Queued":
        return  # the queue may deliver a job twice
    frappe.db.savepoint(SAVEPOINT)
    frappe.flags.error_message = None  # only this check-in may set it
    try:
        result = checkin.commit(frappe.parse_json(job.manifest))
        values = {"status": "Done", "result": frappe.as_json(result), "error": None}
    except (frappe.QueryDeadlockError, frappe.QueryTimeoutError):
        raise  # the database dropped the savepoint as well, and Frappe runs the job again
    except (frappe.ValidationError, frappe.PermissionError) as e:
        values = _failed(reason(e))
    except Exception:
        values = _failed(frappe._("The check-in failed because of an error on the server. Nothing was saved. "
                                  "Try again, or ask your administrator."))
        frappe.log_error(title=f"CAD check-in failed: {checkin_name}")
    frappe.db.set_value(CHECKIN, checkin_name, values)


def _failed(text):
    frappe.db.rollback(save_point=SAVEPOINT)  # gate: ok - the job itself is kept
    return {"status": "Failed", "error": text}


def _insert(request_id, data):
    job = frappe.get_doc({"doctype": CHECKIN, "request_id": request_id, "status": "Queued",
                          "manifest": frappe.as_json(data)})
    frappe.db.savepoint(SAVEPOINT)
    try:
        return job.insert(ignore_permissions=True)  # no role writes check-ins
    except frappe.UniqueValidationError:
        frappe.db.rollback(save_point=SAVEPOINT)  # gate: ok - only this insert
        frappe.clear_last_message()
        # Only a locking read sees a row that another request stored after this one began.
        return _known(request_id, for_update=True)


def _known(request_id, for_update=False):
    """Without the lock, because a running job holds it until everything is stored."""
    return frappe.db.get_value(CHECKIN, {"request_id": request_id}, ["name", "owner", "status", "result", "error"],
                               as_dict=True, for_update=for_update)
