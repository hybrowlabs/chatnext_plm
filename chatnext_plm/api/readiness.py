# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""The readiness check: what would stop PLM from working on this site. It only reads."""

import frappe

from chatnext_plm import sync_jobs
from chatnext_plm.api.guard import require_setup_role
from chatnext_plm.chatnext_plm import notifications
from chatnext_plm.logic import eco_logic, readiness

# PLM enqueues to the first; ERPNext's own jobs, such as a BOM replacement, use the others too.
QUEUES = ("default", "short", "long")
MASTERS = ("Company", "Item Group", "UOM")


def _versions():
    installed = frappe.get_installed_apps()
    return readiness.versions({
        title: frappe.get_attr(app + ".__version__") if app in installed else None
        for title, app in (("Frappe", "frappe"), ("ERPNext", "erpnext"))})


def _erpnext_setup():
    return readiness.erpnext_setup(frappe.is_setup_complete())


def _workers():
    from frappe.desk.doctype.system_health_report.system_health_report import no_wait
    from frappe.utils.background_jobs import generate_qname, get_redis_conn, get_workers

    with no_wait(get_redis_conn):  # otherwise it tries for five seconds when Redis is down
        served = {name for worker in get_workers() for name in worker.queue_names()}
    return readiness.workers(QUEUES, [queue for queue in QUEUES if generate_qname(queue) in served])


def _scheduler():
    from frappe.utils.scheduler import is_schduler_process_running, is_scheduler_inactive

    enabled = not is_scheduler_inactive(verbose=False)
    return readiness.scheduler(enabled, enabled and is_schduler_process_running())


def _mail():
    from frappe.email.doctype.email_account.email_account import EmailAccount

    muted = frappe.are_emails_muted()
    return readiness.mail(muted, muted or bool(EmailAccount.find_default_outgoing()))


def _master_data():
    return readiness.master_data({doctype: len(frappe.get_all(doctype, limit=1)) for doctype in MASTERS})


def _types_and_holders():
    """The change types of the company; the sample one goes away with the sample data."""
    types = {name: [] for name in frappe.get_all("PLM ECO Type", filters={"is_sample": 0}, pluck="name")}
    for row in frappe.get_all("PLM ECO Type Role", fields=["parent", "role"],
                              filters={"parenttype": "PLM ECO Type"}, order_by="idx"):
        if row.role and row.parent in types:
            types[row.parent].append(row.role)
    roles = {role for held in types.values() for role in held}
    return types, notifications.users_by_role(
        [*roles, *eco_logic.DECIDER_ROLES, readiness.ENGINEER, readiness.MANAGER])


def _change_types():
    return readiness.change_types(*_types_and_holders())


def _people():
    return readiness.people(*_types_and_holders())


def people_ready():
    """Whether one person can make a change and another can release it."""
    require_setup_role()
    return _people()[0] == readiness.PASS


def _sync():
    enabled = frappe.db.get_single_value("PLM Settings", "enable_release_sync") != 0
    failed = sum(frappe.db.count(doctype, {"sync_status": "Failed"}) for doctype in sync_jobs.SYNCED_DOCTYPES)
    return readiness.sync(enabled, failed)


CHECKS = (
    ("versions", "Versions", _versions),
    ("erpnext_setup", "ERPNext setup", _erpnext_setup),
    ("workers", "Background workers", _workers),
    ("scheduler", "Scheduler", _scheduler),
    ("mail", "Outgoing email", _mail),
    ("master_data", "ERPNext basics", _master_data),
    ("change_types", "Change types", _change_types),
    ("people", "People", _people),
    ("sync", "Sync to ERPNext", _sync),
)


def _run(check):
    try:
        return check()
    except Exception:
        # One broken check must not hide the others; the details are for the Error Log only.
        frappe.log_error(title="PLM readiness check failed")
        return readiness.WARNING, "This could not be checked. The Error Log has the details.", "Error Log"


def _route(doctype):
    """Where to fix it, for a caller who may open it."""
    if doctype and frappe.has_permission(doctype, "read"):
        return "/desk/" + frappe.scrub(doctype).replace("_", "-")
    return None


@frappe.whitelist()
def get_readiness():
    """Each check: its status (pass, warning or fail), one sentence in fix, and where to do it."""
    require_setup_role()
    checks = []
    for key, label, check in CHECKS:
        status, fix, doctype = _run(check)
        checks.append({"key": key, "label": label, "status": status, "fix": fix, "route": _route(doctype)})
    return checks
