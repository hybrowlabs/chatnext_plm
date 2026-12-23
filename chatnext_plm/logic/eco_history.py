# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""Flatten ECOs and their approval rows into audit lines (framework-free)."""

COLUMNS = [
    ("eco", "ECO", "Link", "PLM ECO", 140),
    ("title", "Title", "Data", None, 200),
    ("eco_type", "Type", "Link", "PLM ECO Type", 120),
    ("state", "State", "Data", None, 100),
    ("requested_by", "Requested By", "Link", "User", 150),
    ("approver_role", "Approver Role", "Link", "Role", 150),
    ("user", "Decided By", "Link", "User", 150),
    ("decision", "Decision", "Data", None, 90),
    ("decided_on", "Decided On", "Datetime", None, 150),
    ("comment", "Comment", "Data", None, 240),
    ("days_to_release", "Days To Release", "Int", None, 110),
]


def columns():
    return [dict(fieldname=f, label=l, fieldtype=t, options=o, width=w) for f, l, t, o, w in COLUMNS]


def _day(v):
    return str(v)[:10] if v else None


def _days(start, end):
    from datetime import date

    if not start or not end:
        return None
    return (date.fromisoformat(_day(end)) - date.fromisoformat(_day(start))).days


def build_rows(ecos, approvals, decision=None):
    """One line per approval row (or one blank-approval line for an ECO without rows).

    ecos: dicts with name, title, eco_type, state, requested_by, creation, released_on.
    approvals: dicts with parent, approver_role, user, decision, comment, decided_on.
    decision: optional filter on the approval decision.
    """
    by_eco = {}
    for a in approvals:
        by_eco.setdefault(a["parent"], []).append(a)
    out = []
    for e in sorted(ecos, key=lambda x: str(x.get("creation")), reverse=True):
        base = dict(eco=e["name"], title=e.get("title"), eco_type=e.get("eco_type"),
                    state=e.get("state"), requested_by=e.get("requested_by"),
                    days_to_release=_days(e.get("creation"), e.get("released_on")))
        rows = by_eco.get(e["name"]) or [{}]
        for a in rows:
            if decision and a.get("decision") != decision:
                continue
            out.append(dict(base, approver_role=a.get("approver_role"), user=a.get("user"),
                            decision=a.get("decision"), decided_on=a.get("decided_on"),
                            comment=a.get("comment")))
    return out
