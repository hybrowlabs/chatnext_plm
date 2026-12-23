# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

"""Framework-free notification recipient and message logic for ECO approvals."""


def pending_approvers(approvals, users_by_role):
    """Users to notify: explicit user on a Pending row, else every user holding
    the row's approver_role. Returns an ordered, de-duplicated list."""
    out = []
    for row in approvals:
        if (row.get("decision") or "Pending") != "Pending":
            continue
        users = [row["user"]] if row.get("user") else users_by_role.get(row.get("approver_role"), [])
        for u in users:
            if u not in out:
                out.append(u)
    return out


def approval_subject(eco_name, title):
    return "Approval requested: %s - %s" % (eco_name, title)


def decision_subject(eco_name, state):
    return "%s is now %s" % (eco_name, state)


def aging_approvals(rows, now, max_age_days=3):
    """rows: [{name, state, modified (datetime)}]; returns ECOs In Approval
    older than max_age_days."""
    return [r for r in rows if r.get("state") == "In Approval"
            and (now - r["modified"]).total_seconds() > max_age_days * 86400]
