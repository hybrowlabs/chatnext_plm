# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""Framework-free persona rules: landing resolution, queues, supplier sharing.

Nothing here imports frappe; the whitelisted API modules feed it plain dicts.
"""
from collections import namedtuple
from datetime import date, datetime
from html.parser import HTMLParser
from urllib.parse import quote

from chatnext_plm.logic.eco_logic import current_rows, waiting_since

Persona = namedtuple("Persona", "key title role home_page workspace priority")

# Route of the exported Studio app; each persona page sits at /<app>/<persona key>.
STUDIO_APP_ROUTE = "plm"

# priority: lower wins when a user holds several persona roles.
PERSONAS = (
    Persona("admin", "Administrator", "PLM Administrator", "plm-admin-home", "PLM Administrator", 1),
    Persona("manager", "PLM manager", "PLM Manager", "plm-manager-home", "PLM Manager", 2),
    Persona("approver", "ECO approver", "PLM Approver", "plm-approver-home", "PLM Approver", 3),
    Persona("engineer", "Design engineer", "PLM Engineer", "plm-engineer-home", "PLM Engineer", 4),
    Persona("doccontrol", "Document controller", "PLM Document Controller",
            "plm-doccontrol-home", "PLM Document Controller", 4),
    Persona("planner", "Production planner", "PLM Planner", "plm-planner-home", "PLM Planner", 5),
    Persona("quality", "Quality manager", "PLM Quality Manager", "plm-quality-home", "PLM Quality Manager", 5),
    Persona("supplier", "Supplier collaborator", "PLM Supplier", "plm-supplier-home",
            "PLM Supplier", 6),
    Persona("viewer", "Read-only stakeholder", "PLM Viewer", "plm-viewer-home", "PLM Viewer", 7),
)

BY_KEY = {p.key: p for p in PERSONAS}
BY_ROLE = {p.role: p for p in PERSONAS}

ECO_OPEN_STATES = ("Submitted", "In Approval", "Approved")
DECISIONS = ("Approved", "Rejected")
# Not strftime: its month names follow the server's locale.
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def page_route(p):
    return "/%s/%s" % (STUDIO_APP_ROUTE, p.key)


def role_home_page_map():
    """Mapping for the role_home_page hook."""
    return {p.role: page_route(p) for p in PERSONAS}


NAV_LABELS = {"admin": "Admin", "manager": "Manage", "approver": "Approvals", "engineer": "Design",
              "doccontrol": "Document control", "planner": "Planning", "quality": "Quality",
              "supplier": "Shared with me", "viewer": "Find parts"}
# A user with one role sees its home under the name of that page.
HOME_LABELS = {"manager": "Today", "approver": "To review", "engineer": "My work",
               "doccontrol": "Documents", "planner": "Changes", "supplier": "My parts",
               "viewer": "Search", "quality": "To review"}
# And its icon there, where the mock-ups differ from the role's own.
HOME_ICONS = {"manager": "lucide-house", "engineer": "lucide-house",
              "doccontrol": "lucide-file-text",
              "planner": "lucide-git-pull-request-arrow", "supplier": "lucide-package"}
# A role's other pages, listed under its home: (page route, label).
NAV_PAGES = {"manager": (("stuck", "Stuck"), ("schedule", "Schedule"), ("sync", "Sync")),
             "doccontrol": (("shares", "Shares"), ("checkouts", "Check-outs")),
             "planner": (("work-orders", "Work orders"), ("upcoming", "Upcoming")),
             "approver": (("decided", "Decided"),),
             "quality": (("decided", "Decided"),)}
NAV_ICONS = {"stuck": "lucide-triangle-alert", "schedule": "lucide-calendar-days",
             "sync": "lucide-refresh-cw", "checkouts": "lucide-lock", "shares": "lucide-send",
             "work-orders": "lucide-cog", "upcoming": "lucide-calendar-clock",
             "decided": "lucide-clock",
             "admin": "lucide-settings", "manager": "lucide-chart-gantt",
             "approver": "lucide-circle-check", "engineer": "lucide-pencil-ruler",
             "doccontrol": "lucide-files", "planner": "lucide-calendar", "quality": "lucide-shield-check",
             "supplier": "lucide-share-2", "viewer": "lucide-search",
             "PLM Item Revision": "lucide-package", "PLM BOM": "lucide-list-tree",
             "PLM ECO": "lucide-git-pull-request-arrow", "PLM Document": "lucide-file-text"}
# Record lists every page links to, for desk users who may read them.
NAV_LISTS = (("Parts", "PLM Item Revision"), ("BOMs", "PLM BOM"), ("Changes", "PLM ECO"),
             ("Documents", "PLM Document"))

# Pass every role guard.
SUPERVISORS = ("PLM Administrator", "PLM Manager", "System Manager")

# Internal roles that read parts: the parts list and the part page are theirs.
PART_READERS = ("PLM Engineer", "PLM Approver", "PLM Quality Manager", "PLM Planner",
                "PLM Document Controller", "PLM Viewer")

# The lists that have a page of their own in the app, and the roles it serves (None: everyone).
APP_LISTS = {"PLM ECO": ("/%s/changes" % STUDIO_APP_ROUTE, None),
             "PLM Document": ("/%s/documents" % STUDIO_APP_ROUTE, None),
             "PLM Item Revision": ("/%s/parts" % STUDIO_APP_ROUTE, PART_READERS + SUPERVISORS)}


def record_route(roles, doctype, name, state=None):
    """The page where these roles see or act on a record, or None. state is a change order's."""
    def page(key, record=None):
        return "/%s/%s%s" % (STUDIO_APP_ROUTE, key, "/" + quote(record, safe="") if record else "")

    reads_parts = has_any_role(roles, PART_READERS + SUPERVISORS)
    controls = has_any_role(roles, ("PLM Document Controller",) + SUPERVISORS)
    if doctype == "PLM Supplier Share":
        return page("shares") if controls else page("supplier")
    if doctype == "PLM Document" and not name:
        return page("doccontrol") if controls else None
    if doctype == "PLM ECO" and not name:  # a message about several changes that are due
        return page("schedule") if has_any_role(roles, ("PLM Manager",)) else None
    if doctype == "PLM Sync Log":  # a message about several failed syncs
        return page("sync") if has_any_role(roles, SUPERVISORS) else None
    if not name or not reads_parts:
        return None
    if doctype == "PLM ECO":
        if state == "In Approval" and has_any_role(roles, ("PLM Approver", "PLM Quality Manager")):
            return page("review", name)
        if state == "Approved" and has_any_role(roles, ("PLM Manager",)):
            return page("release", name)
        if state in ECO_OPEN_STATES and has_any_role(roles, ("PLM Planner",)):
            return page("impact", name)
        return page("change", name)
    if doctype == "PLM Document":
        if has_any_role(roles, ("PLM Engineer",) + SUPERVISORS):
            return page("document", name)
        return page("document-release", name) if controls else page("documents")
    pages = {"PLM Item Revision": "part", "PLM ECR": "request"}
    return page(pages[doctype], name) if doctype in pages else None


def navigation(roles, desk_doctypes):
    """The app menu: the pages the roles give, then the lists in desk_doctypes."""
    own = sorted((BY_ROLE[r] for r in set(roles) if r in BY_ROLE), key=lambda p: (p.priority, p.key))
    if not own and "System Manager" in roles:  # who installed the app has no PLM role yet
        own = [BY_KEY["admin"]]
    items = []
    for p in own:
        label = HOME_LABELS.get(p.key) if len(own) == 1 else None
        items.append({"key": p.key, "label": label or NAV_LABELS[p.key], "route": page_route(p),
                      "icon": HOME_ICONS.get(p.key, NAV_ICONS[p.key])
                      if len(own) == 1 else NAV_ICONS[p.key]})
        listed = [i["key"] for i in items]  # two roles can share a page
        items += [{"key": key, "label": label, "route": "/%s/%s" % (STUDIO_APP_ROUTE, key),
                   "icon": NAV_ICONS[key]} for key, label in NAV_PAGES.get(p.key, ())
                  if key not in listed]
    if own:
        items[0]["heading"] = own[0].title if len(own) == 1 else "My pages"
    pages_listed = len(items)
    for label, doctype in NAV_LISTS:
        if doctype in desk_doctypes:
            slug = doctype.lower().replace(" ", "-")
            items.append({"key": slug, "label": label, "route": _list_route(roles, doctype, slug),
                          "icon": NAV_ICONS[doctype]})
    if len(items) > pages_listed:
        items[pages_listed]["heading"] = "Library"
        _fit_tabs(items, pages_listed, [p.key for p in own])
    return items


def _fit_tabs(items, pages_listed, own):
    """Mark what the phone's tabs leave out; the side bar ignores what is only a tab."""
    lists = items[pages_listed:]
    if own == ["engineer"]:
        for item in lists:
            if item["label"] == "BOMs":
                item["no_tab"] = True
        return
    in_app = [i for i in lists if i["route"].startswith("/%s/" % STUDIO_APP_ROUTE)]
    library = {"key": "library", "label": "Library", "route": (in_app or lists)[0]["route"],
               "icon": "lucide-layers", "tab_only": True,
               "lists": [{k: i[k] for k in ("key", "label", "route")} for i in lists],
               "covers": [i["key"] for i in lists]}
    for item in lists:
        item["no_tab"] = True
    items.append(library)


def _list_route(roles, doctype, slug):
    route, served = APP_LISTS.get(doctype, (None, None))
    if route and (served is None or has_any_role(roles, served)):
        return route
    return "/desk/" + slug


def resolve_persona(roles):
    """Highest-priority persona for a collection of role names, or None."""
    matched = [BY_ROLE[r] for r in roles if r in BY_ROLE]
    if not matched:
        return None
    return min(matched, key=lambda p: (p.priority, p.key))


def home_route_for(roles):
    p = resolve_persona(roles)
    return page_route(p) if p else None


def has_any_role(roles, allowed):
    return bool(set(roles) & set(allowed))


# ---- approvals -----------------------------------------------------------

def pending_rows_for(rows, user, roles):
    """Indexes of Pending approval rows the user may decide.

    A row targets a named user, or (when no user is set) anyone holding its role.
    A row of a later stage waits for the earlier stages.
    """
    current = current_rows(rows)
    out = []
    for i, r in enumerate(rows):
        if r not in current:
            continue
        if r.get("user"):
            if r["user"] == user:
                out.append(i)
        elif r.get("approver_role") in set(roles):
            out.append(i)
    return out


def validate_decision(decision, comment):
    """Raise ValueError for an invalid decision; rejection needs a comment."""
    if decision not in DECISIONS:
        raise ValueError("The decision must be one of: %s" % ", ".join(DECISIONS))
    if decision == "Rejected" and not (comment or "").strip():
        raise ValueError("Enter a comment to reject this change")


def apply_decision(rows, user, roles, decision, comment, now):
    """Return updated rows with the user's first decidable row decided."""
    validate_decision(decision, comment)
    idx = pending_rows_for(rows, user, roles)
    if not idx:
        raise PermissionError("No approval of this change is waiting for you")
    new = [dict(r) for r in rows]
    row = new[idx[0]]
    row.update(decision=decision, comment=comment or "", decided_on=now, user=user)
    return new


# ---- ageing and queues ---------------------------------------------------

def _dt(v):
    if isinstance(v, datetime):
        return v
    return datetime.fromisoformat(str(v).replace(" ", "T"))


def short_date(value, today):
    """"24 Dec" for a stored date or time, with the year when it is not today's."""
    if not value:
        return ""
    day = date.fromisoformat(str(value)[:10])
    text = "%d %s" % (day.day, MONTHS[day.month - 1])
    return text if day.year == today.year else "%s %d" % (text, day.year)


def short_time(value, today):
    """"24 Dec, 17:30" for a stored time."""
    return value and "%s, %s" % (short_date(value, today), str(value)[11:16]) or ""


def days_between(since, now):
    return max((_dt(now) - _dt(since)).days, 0)


def aging(records, now, min_days, since_field="modified"):
    """Records waiting at least min_days, oldest first, with a days_waiting key."""
    out = []
    for r in records:
        since = waiting_since(r) if since_field == "modified" else r[since_field]
        d = days_between(since, now)
        if d >= min_days:
            out.append(dict(r, days_waiting=d))
    return sorted(out, key=lambda r: -r["days_waiting"])


def stale_checkouts(documents, now, min_days=7):
    held = [d for d in documents if d.get("checked_out_by")]
    return aging(held, now, min_days, since_field="checked_out_on")


# ---- planner impact ------------------------------------------------------

def summarise_impact(eco_items, open_work_orders, bins):
    """One row per affected item: open work orders and on-hand quantity."""
    wo_count, on_hand = {}, {}
    for wo in open_work_orders:
        wo_count[wo["production_item"]] = wo_count.get(wo["production_item"], 0) + 1
    for b in bins:
        on_hand[b["item_code"]] = on_hand.get(b["item_code"], 0.0) + float(b.get("actual_qty") or 0)
    rows = []
    for it in eco_items:
        code = it["item_code"]
        rows.append(dict(
            eco=it.get("eco"), item_code=code,
            open_work_orders=wo_count.get(code, 0), on_hand=on_hand.get(code, 0.0),
            disposition=it.get("disposition_of_stock") or "",
        ))
    return rows


DISPOSITIONS = ("Use as is", "Rework", "Scrap")


def validate_disposition(value):
    if value not in DISPOSITIONS:
        raise ValueError("Choose a stock decision: %s or %s" % (", ".join(DISPOSITIONS[:-1]), DISPOSITIONS[-1]))


# ---- supplier sharing ----------------------------------------------------

def shared_released(records, shares, user):
    """Only Released records whose name is shared with this user."""
    allowed = {s["item_revision"] for s in shares if s.get("user") == user}
    return [r for r in records if r.get("state") == "Released" and r["name"] in allowed]


def previous_confirmed_revision(record, records, shares, user):
    """Letter of the latest earlier revision of this part that the user had confirmed."""
    confirmed = {s["item_revision"] for s in shares
                 if s.get("user") == user and s.get("acknowledged")}
    earlier = [r for r in records
               if r["name"] in confirmed and r.get("part_number") == record.get("part_number")
               and r.get("released_on") and record.get("released_on")
               and r["released_on"] < record["released_on"]]
    return max(earlier, key=lambda r: r["released_on"])["revision"] if earlier else None


def can_supplier_acknowledge(share, user):
    return share.get("user") == user and not share.get("acknowledged")


def file_info(url, size):
    """"PDF · 1.2 MB" for a stored file; either part is left out when unknown."""
    name = (url or "").rsplit("/", 1)[-1]
    parts = [name.rsplit(".", 1)[1].upper()] if "." in name else []
    if size:
        if size < 1024:
            parts.append("%d B" % size)
        elif size < 1024 * 1024:
            parts.append("%d KB" % round(size / 1024))
        else:
            parts.append("%.1f MB" % (size / (1024 * 1024)))
    return " · ".join(parts)


class _Text(HTMLParser):
    BLOCKS = ("br", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "p", "pre", "tr")

    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        # What follows a block or a cell must not run into its last word.
        if tag in self.BLOCKS:
            self.parts.append("\n")
        elif tag in ("td", "th"):
            self.parts.append(" ")

    def handle_data(self, data):
        self.parts.append(data)


def plain_text(markup):
    """A rich-text value as lines of text, for a page that shows text only."""
    parser = _Text()
    parser.feed(markup or "")
    parser.close()
    return "\n".join(line.strip() for line in "".join(parser.parts).split("\n") if line.strip())
