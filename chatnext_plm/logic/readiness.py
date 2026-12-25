# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""What a site needs before PLM works on it. Framework-free: api/readiness.py collects the facts.

Each rule returns (status, message, doctype): what to do in one plain sentence, and the DocType to
open for it, if there is one.
"""

from chatnext_plm.logic import eco_logic

PASS, WARNING, FAIL = "pass", "warning", "fail"

# The same limits as [tool.bench.frappe-dependencies] in pyproject.toml.
VERSIONS = {"Frappe": ("16.60.0", 17), "ERPNext": ("16.0.0", 17)}
ENGINEER, MANAGER = "PLM Engineer", "PLM Manager"


def _numbers(version):
    """(16, 60, 0) for "16.60.0" and "16.60.0-dev"."""
    parts = str(version or "").split("-")[0].split(".")
    return tuple(int(part) if part.isdigit() else 0 for part in parts)


def versions(installed):
    """installed: {"Frappe": "16.60.0", "ERPNext": None}, None for an app the site does not have."""
    for app, (lowest, too_new) in VERSIONS.items():
        version = installed.get(app)
        if not version:
            return FAIL, "%s is not installed on this site. Install version %s or later." % (app, lowest), None
        if not _numbers(lowest) <= _numbers(version) < (too_new,):
            return FAIL, "%s is version %s. PLM needs %s or later, below %s." % (
                app, version, lowest, too_new), None
    return PASS, "Frappe %s and ERPNext %s." % (installed["Frappe"], installed["ERPNext"]), None


def erpnext_setup(finished):
    if not finished:
        return FAIL, "Finish the ERPNext setup wizard. It creates your company and its defaults.", None
    return PASS, "The ERPNext setup wizard is finished.", None


def workers(needed, served):
    """needed: the queues PLM uses. served: the queues that at least one worker listens to."""
    idle = [queue for queue in needed if queue not in served]
    if idle:
        return FAIL, "No background worker is running for: %s. Start the workers, or nothing reaches ERPNext." % (
            ", ".join(idle)), "RQ Worker"
    return PASS, "Background workers are running.", None


def scheduler(enabled, running):
    if not enabled:
        return FAIL, ("The scheduler is off. Turn it on, or reminders, dated releases and sync retries "
                      "will not run."), "System Settings"
    if not running:
        return WARNING, "The scheduler is on, but its process was not found. Check that it is started.", None
    return PASS, "The scheduler is running.", None


def mail(muted, has_account):
    if muted:
        return WARNING, "Email is switched off for this site, so nobody gets PLM messages by email.", None
    if not has_account:
        return WARNING, ("Add a default outgoing email account. Until then, PLM messages only show "
                         "inside the app."), "Email Account"
    return PASS, "Outgoing email is set up.", None


def master_data(counts):
    """counts: {"Company": 1, "Item Group": 0, "UOM": 5}."""
    missing = [doctype for doctype, count in counts.items() if not count]
    if missing:
        return FAIL, "ERPNext has no %s yet. Add at least one of each." % ", ".join(missing), missing[0]
    return PASS, "ERPNext has a company, item groups and units.", None


def change_types(types, holders):
    """types: {name: its approver roles}. holders: {role: its enabled users}."""
    doctype = "PLM ECO Type"
    if not types:
        return FAIL, "Add a change type with an approver role. Without one, nobody can submit a change.", doctype
    unready = {}
    for name, roles in types.items():
        unheld = eco_logic.roles_without_decider(roles, holders, ())
        if not roles:
            unready[name] = "Change type %s has no approver role. Add one." % name
        elif unheld:
            unready[name] = "Nobody can approve change type %s as %s. Give that role to a user." % (
                name, " or ".join(unheld))
    if unready:
        # One ready type is enough to work with.
        return FAIL if len(unready) == len(types) else WARNING, next(iter(unready.values())), doctype
    return PASS, "Every change type has someone to approve it.", None


def people(types, holders):
    """The author of a change cannot approve or release it, so one person is never enough."""
    engineers, managers = (set(holders.get(role, ())) for role in (ENGINEER, MANAGER))
    for role, users in ((ENGINEER, engineers), (MANAGER, managers)):
        if not users:
            return FAIL, "No enabled user has the role %s. Give it to someone." % role, "User"
    if not any(managers - {engineer} for engineer in engineers):
        return FAIL, ("The only %s is also the only %s, and nobody may release their own work. "
                      "Give one of the roles to someone else." % (MANAGER, ENGINEER)), "User"
    ready = [roles for roles in types.values()
             if roles and not eco_logic.roles_without_decider(roles, holders, ())]
    if not ready:
        return FAIL, "Nobody can approve a change yet. Give an approver role to a user.", "User"
    if not any(managers - {engineer} and not eco_logic.roles_without_decider(roles, holders, {engineer})
               for engineer in engineers for roles in ready):
        return FAIL, ("The only approver is also the only engineer, and nobody may approve their own "
                      "change. Give one of the roles to someone else."), "User"
    return PASS, "An engineer, an approver and a manager are ready.", None


def sync(enabled, failed):
    if not enabled:
        return WARNING, ("Release sync is off, so released parts and BOMs do not reach ERPNext. "
                         "Turn it on in PLM Settings."), "PLM Settings"
    if failed:
        count = "1 record" if failed == 1 else "%d records" % failed
        return WARNING, "%s did not reach ERPNext. See why in the sync log, then retry." % count, "PLM Sync Log"
    return PASS, "Released parts and BOMs go to ERPNext.", None
