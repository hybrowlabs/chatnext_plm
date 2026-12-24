# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

"""Framework-free notification recipient and message logic for ECO approvals."""

from html import escape

from chatnext_plm.logic.eco_logic import current_rows, waiting_since


def pending_approvers(approvals, users_by_role):
    """Users to notify: explicit user on a Pending row, else every user holding
    the row's approver_role. Returns an ordered, de-duplicated list."""
    out = []
    for row in current_rows(approvals):
        users = [row["user"]] if row.get("user") else users_by_role.get(row.get("approver_role"), [])
        for u in users:
            if u not in out:
                out.append(u)
    return out


APPROVAL_PREFIX = "Approval requested: "


def approval_subject(eco_name, title):
    return "%s%s - %s" % (APPROVAL_PREFIX, eco_name, title)


def decision_subject(eco_name, state):
    return "%s is now %s" % (eco_name, state)


def decision_message(eco_name, state, approvals, url):
    """HTML body of the requester's mail; a rejection says who rejected it and why."""
    lines = [escape(decision_subject(eco_name, state))]
    if state == "Rejected":
        lines += [escape("%s: %s" % (row.get("user") or row.get("approver_role"),
                                     row.get("comment") or "")).replace("\n", "<br>")
                  for row in approvals if row.get("decision") == "Rejected"]
    lines.append('<a href="%s">%s</a>' % (escape(url), escape(eco_name)))
    return "<br>".join(lines)


def review_subject(name, by):
    return "%s was submitted for review by %s" % (name, by)


def aging_approvals(rows, now, max_age_days=3):
    """rows: [{name, state, submitted_on, modified (datetimes)}]; returns ECOs In Approval
    older than max_age_days. A row's asked_on, when its current stage was asked, counts first."""
    return [r for r in rows if r.get("state") == "In Approval"
            and (now - (r.get("asked_on") or waiting_since(r))).total_seconds() > max_age_days * 86400]


def stale_checkouts(rows, now, max_age_days=7):
    """rows: [{name, title, checked_out_by, checked_out_on (datetime)}]; returns
    documents checked out for more than max_age_days, oldest first. A value of
    0 (or less) disables the check."""
    if not max_age_days or max_age_days <= 0:
        return []
    out = [r for r in rows if r.get("checked_out_by") and r.get("checked_out_on")
           and (now - r["checked_out_on"]).total_seconds() > max_age_days * 86400]
    return sorted(out, key=lambda r: r["checked_out_on"])


def check_out_ended_subject(name, title, by):
    return "Check-out ended: %s - %s was released from your check-out by %s" % (name, title, by)


def stale_checkout_subject(name, title, user, days):
    return "Check-out reminder: %s - %s has been checked out by %s for %d days" % (name, title, user, days)
