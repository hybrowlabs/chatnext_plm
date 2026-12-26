# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

"""Framework-free notification recipient and message logic for ECO approvals."""

from datetime import timedelta
import re
from html import escape, unescape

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


STOCK_PREFIX = "Stock decision needed: "


def stock_question(eco_name):
    return STOCK_PREFIX + eco_name


def stock_questions_subject(count):
    return "Reminder: %d change%s for a stock decision" % (count, " waits" if count == 1 else "s wait")


def approval_subject(eco_name, title):
    return "%s%s - %s" % (APPROVAL_PREFIX, eco_name, title)


def undecidable_subject(eco_name, title):
    return "Nobody can decide the approval: %s - %s" % (eco_name, title)


def request_waits_subject(name, title):
    return "Reminder: change request waits for a decision: %s - %s" % (name, title)


def undecidable_request_subject(name, title):
    return "Nobody can decide the change request: %s - %s" % (name, title)


def unanswered_request_subject(name, title):
    return "Reminder: approved change request needs a change order: %s - %s" % (name, title)


def request_released_subject(name, title, eco_name):
    return "The change for your request %s - %s is released: %s" % (name, title, eco_name)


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


def plain(subject):
    """The text of a stored subject, which Frappe keeps as HTML."""
    return unescape(re.sub(r"<[^>]*>", "", subject or "")).strip()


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


def checked_in_the_day_before(documents, versions, now):
    """The documents whose current version was checked in on the calendar day before now.

    A daily job then names each check-in once.
    """
    yesterday = now.date() - timedelta(days=1)
    checked_in = {(v["parent"], v["version"]): v["checked_in_on"] for v in versions}
    out = []
    for document in documents:
        on = checked_in.get((document["name"], document["version"]))
        if on and on.date() == yesterday:
            out.append(document)
    return sorted(out, key=lambda d: d["name"])


def waiting_for_release_subject(count):
    return "Waiting for release: %d document%s checked in yesterday" % (count, "" if count == 1 else "s")


#: The work of these changes has stopped, so nobody is asked to do its tasks.
STATES_WITHOUT_TASKS = ("Rejected", "Cancelled")


def _open_tasks(eco):
    """[(user, subject)] of the open tasks somebody holds."""
    if not eco or eco.get("state") in STATES_WITHOUT_TASKS:
        return []
    return [(t.get("assigned_to"), t.get("subject") or "") for t in eco.get("tasks") or []
            if t.get("assigned_to") and t.get("status") == "Open"]


def new_tasks(eco, before):
    """{user: [subject]} of the open tasks that ``before`` did not give them."""
    had, out = _open_tasks(before), {}
    for user, subject in _open_tasks(eco):
        if (user, subject) not in had:
            out.setdefault(user, []).append(subject)
    return out


def tasks_subject(eco_name, title, count):
    return "%s for you: %s - %s" % ("Task" if count == 1 else "%d tasks" % count, eco_name, title)


def due_tasks_subject(count):
    return "Reminder: %d change order task%s due" % (count, " is" if count == 1 else "s are")


def waiting_reviews_subject(count):
    return "Reminder: %d part%s or BOM%s in review" % (count, *("" if count == 1 else "s",) * 2)


def part_change(part, old, new):
    """What happened to a part: ``new`` is None when no revision follows."""
    return "%s revision %s is %s" % (part, old, "replaced by %s" % new if new else "obsolete")


def open_orders_subject(changes, count):
    return "%s: %d open order%s" % (
        changes[0] if len(changes) == 1 else "%d ordered parts have changed" % len(changes), count, "" if count == 1 else "s")


def due_releases_subject(count):
    return "Waiting for release: %d approved change%s reached %s effective date" % (
        (count, "", "its") if count == 1 else (count, "s", "their"))


def document_replaced_subject(name, count):
    return "%s replaces a document that %d part revision%s still use%s" % (
        name, count, *(("", "s") if count == 1 else ("s", "")))


def check_out_ended_subject(name, title, by):
    return "Check-out ended: %s - %s was released from your check-out by %s" % (name, title, by)


def stale_checkout_subject(name, title, user, days):
    return "Check-out reminder: %s - %s has been checked out by %s for %d days" % (name, title, user, days)


def file_ready_subject(title, parts):
    return "New file for %s: %s" % (parts[0] if len(parts) == 1 else "%d of your parts" % len(parts), title)


def retired_part_subject(name, count):
    return "%s is obsolete and was shared with %d supplier%s" % (name, count, "" if count == 1 else "s")


def obsolete_component_subject(name, count):
    return "%s is obsolete and %d BOM%s it" % (name, count, " still uses" if count == 1 else "s still use")
