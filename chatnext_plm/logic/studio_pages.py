# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""Definitions of the persona pages, rendered to Frappe Studio's standard-app files.

Edit the specs here, then run scripts/build_studio.py. Frappe imports the files
under studio/ on install and migrate. Nothing here imports frappe.
"""
import json

from chatnext_plm.logic import persona

APP = persona.STUDIO_APP_ROUTE
API = "chatnext_plm.api."
# Frappe re-imports a file only when this changes: bump it with any page change.
MODIFIED = "2026-12-23 00:00:00.000000"

INK, MUTED, FAINT = "var(--ink-gray-8)", "var(--ink-gray-6)", "var(--ink-gray-5)"


def _go(path, field=None):
    """Script opening a desk route, optionally for the record in the clicked row."""
    target = "'/desk/%s'" % path
    if field:
        target = "'/desk/%s/' + encodeURIComponent(item.%s)" % (path, field)
    return "window.location.assign(%s)" % target


def _listing(source, title, items, columns, empty, open_doctype=None, open_field="name", action=None):
    return dict(source=source, title=title, items=items, columns=columns, empty=empty,
                open=_go(open_doctype, open_field) if open_doctype else None, action=action)


def _card(title, source, value):
    return dict(title=title, source=source, value=value)


ACKNOWLEDGE = (
    "call('%ssupplier.acknowledge', {share: item.share})"
    ".then(() => { toast.success('Receipt acknowledged'); parts.reload() })"
    ".catch((e) => toast.error(e.messages?.[0] || 'Could not acknowledge. Try again.'))" % API)

# Per persona key: resources {name: (method, params)}, cards, lists, primary action.
SPECS = {
    "admin": dict(
        resources={"health": ("admin.get_health", None)},
        cards=[_card("Failed item syncs", "health", "health.data?.failed_item_syncs"),
               _card("Failed BOM syncs", "health", "health.data?.failed_bom_syncs")],
        lists=[_listing("health", "Recent sync failures", "health.data?.sync_failures",
                        [("Object", "object_type"), ("Message", "message"), ("When", "timestamp")],
                        "No failed syncs", "plm-sync-log")],
        primary=("Open sync log", _go("plm-sync-log"))),
    "manager": dict(
        resources={"aging": ("manager.card_aging_ecos", None),
                   "stuck": ("manager.get_stuck_ecos", None)},
        cards=[_card("Aging change orders", "aging", "aging.data?.value")],
        lists=[_listing("stuck", "Waiting too long", "stuck.data",
                        [("Change order", "title"), ("State", "state"), ("Days", "days_waiting")],
                        "No change order is stuck", "plm-eco")],
        primary=("Open change orders", _go("plm-eco"))),
    "approver": dict(
        resources={"waiting": ("approver.card_waiting_for_me", None),
                   "oldest": ("approver.card_oldest_waiting_days", None),
                   "queue": ("approver.get_queue", None)},
        cards=[_card("Waiting for me", "waiting", "waiting.data?.value"),
               _card("Oldest, in days", "oldest", "oldest.data?.value")],
        lists=[_listing("queue", "My approval queue", "queue.data",
                        [("Change order", "title"), ("Type", "eco_type"),
                         ("Priority", "priority"), ("Days", "days_waiting")],
                        "Nothing is waiting for your decision", "plm-eco")],
        primary=("Open change orders", _go("plm-eco"))),
    "engineer": dict(
        resources={"work": ("engineer.get_workbench", None)},
        cards=[_card("Draft parts", "work", "work.data?.drafts?.length"),
               _card("My open changes", "work", "work.data?.ecos?.length"),
               _card("Checked out", "work", "work.data?.checked_out?.length")],
        lists=[_listing("work", "My drafts", "work.data?.drafts",
                        [("Part", "part_number"), ("Rev", "revision"), ("Title", "title")],
                        "You have no drafts", "plm-item-revision"),
               _listing("work", "My change orders", "work.data?.ecos",
                        [("Change order", "title"), ("State", "state")],
                        "You have no open change orders", "plm-eco"),
               _listing("work", "Checked out by me", "work.data?.checked_out",
                        [("Document", "title"), ("Version", "version")],
                        "You hold no documents", "plm-document")],
        primary=("New part revision", _go("plm-item-revision/new"))),
    "doccontrol": dict(
        resources={"stale": ("doccontrol.card_stale_checkouts", None),
                   "checkouts": ("doccontrol.get_checkouts", None)},
        cards=[_card("Stale check-outs", "stale", "stale.data?.value")],
        lists=[_listing("checkouts", "Checked-out documents", "checkouts.data",
                        [("Document", "title"), ("Held by", "checked_out_by"), ("Days", "days_waiting")],
                        "No document is checked out", "plm-document")],
        primary=("Open documents", _go("plm-document"))),
    "planner": dict(
        resources={"affected": ("planner.card_ecos_with_open_wos", None),
                   "impact": ("planner.get_impact_table", None)},
        cards=[_card("Changes with open work orders", "affected", "affected.data?.value")],
        lists=[_listing("impact", "Production impact", "impact.data",
                        [("Change order", "eco"), ("Item", "item_code"), ("Work orders", "open_work_orders"),
                         ("On hand", "on_hand"), ("Disposition", "disposition")],
                        "No pending change affects stock or production", "plm-eco", "eco")],
        primary=("Open work orders", _go("work-order"))),
    "quality": dict(
        resources={"open": ("quality.card_open_quality_ecos", None),
                   "summary": ("quality.get_summary", None)},
        cards=[_card("Open quality changes", "open", "open.data?.value")],
        lists=[_listing("summary", "Open change orders", "summary.data?.open_ecos",
                        [("Change order", "title"), ("Type", "eco_type"), ("State", "state")],
                        "No quality change is open", "plm-eco"),
               _listing("summary", "Released documents", "summary.data?.released_documents",
                        [("Type", "doc_type"), ("Count", "n")],
                        "No document is released yet")],
        primary=("Open change orders", _go("plm-eco"))),
    "supplier": dict(
        resources={"parts": ("supplier.get_shared_parts", None)},
        cards=[],
        lists=[_listing("parts", "Parts shared with you", "parts.data",
                        [("Part", "part_number"), ("Rev", "revision"), ("Title", "title"),
                         ("Released", "released_on")],
                        "Nothing has been shared with you yet",
                        action=("Acknowledge", ACKNOWLEDGE, "!item.acknowledged"))],
        primary=None),
    "viewer": dict(
        resources={"parts": ("viewer.search_parts", {"text": "{{ search }}"})},
        variables=[("search", "String", "")],
        search="Search by part number or title",
        cards=[],
        lists=[_listing("parts", "Released parts", "parts.data",
                        [("Part", "part_number"), ("Rev", "revision"), ("Title", "title"),
                         ("Released", "released_on")],
                        "No released part matches", "plm-item-revision")],
        primary=None),
}


class _Page:
    """Builds one block tree with stable, unique component ids."""

    def __init__(self):
        self.count = 0

    def block(self, name, props=None, styles=None, children=None, **extra):
        self.count += 1
        out = {"componentId": "%s-%d" % (name, self.count), "componentName": name}
        if name == "div":
            out["originalElement"] = "div"
        if props:
            out["componentProps"] = props
        if styles:
            out["baseStyles"] = styles
        if children:
            out["children"] = children
        out.update(extra)
        return out

    def box(self, children, direction="column", gap="8px", **styles):
        base = {"display": "flex", "flexDirection": direction, "gap": gap, "width": "100%"}
        base.update(styles)
        return self.block("div", styles=base, children=children)

    def text(self, text, size="text-base", color=INK, **extra):
        return self.block("TextBlock", {"text": text, "fontSize": size}, {"color": color}, **extra)

    def button(self, label, variant, script, **extra):
        return self.block(
            "Button", {"label": label, "variant": variant},
            componentEvents={"click": {"action": "Run Script", "event": "click", "script": script}},
            **extra)

    def listing(self, spec):
        source, columns, action = spec["source"], spec["columns"], spec["action"]
        tracks = ["minmax(0, 1fr)"] * len(columns) + (["8rem"] if action else [])
        head = [self.block("ListHeaderCell", children=[self.text(label, "text-sm", MUTED)])
                for label, _ in columns]
        cells = [self.block("ListCell", children=[self.text("{{ item.%s }}" % field)])
                 for _, field in columns]
        if action:
            label, script, condition = action
            head.append(self.block("ListHeaderCell", children=[self.text("", "text-sm", MUTED)]))
            cells.append(self.block("ListCell", children=[
                self.button(label, "subtle", script, visibilityCondition=condition)]))
        row = self.block("ListRow", {"value": "{{ value }}"}, children=cells)
        if spec["open"]:
            row["componentEvents"] = {
                "click": {"action": "Run Script", "event": "click", "script": spec["open"]}}
        rows = self.block(
            "ListRows", {"items": "{{ %s || [] }}" % spec["items"]},
            componentSlots={"default": {"slotName": "default", "slotContent": [row]}})
        table = self.block(
            "List", {"columns": tracks, "rowHeight": 44}, {"width": "100%"},
            [self.block("ListHeader", children=head), rows],
            visibilityCondition="%s?.length" % spec["items"])
        return self.box([
            self.text(spec["title"], "text-lg"),
            table,
            self.text(spec["empty"], color=FAINT, visibilityCondition="%s.fetched && !%s?.length"
                      % (source, spec["items"])),
            self.text("Could not load this list. Reload the page to try again.",
                      color="var(--ink-red-5)", visibilityCondition="%s.error" % source),
        ])

    def tree(self, heading, spec):
        header = [self.text(heading, "text-xl")]
        if spec["primary"]:
            header.append(self.button(spec["primary"][0], "solid", spec["primary"][1]))
        body = []
        if spec["cards"]:
            body.append(self.box(
                [self.block("NumberCard", {"title": c["title"], "value": "{{ %s ?? 0 }}" % c["value"]},
                            {"flex": "1 1 200px"}, visibilityCondition="%s.fetched" % c["source"])
                 for c in spec["cards"]],
                direction="row", gap="12px", flexWrap="wrap"))
        if spec.get("search"):
            body.append(self.block(
                "TextInput", {"placeholder": spec["search"],
                              "modelValue": {"$type": "variable", "name": "search"}},
                {"width": "100%"}))
        body.extend(self.listing(item) for item in spec["lists"])
        children = [
            self.box(header, direction="row", justifyContent="space-between", alignItems="center",
                     padding="12px 20px", borderBottomWidth="1px",
                     borderColor="var(--outline-gray-1)"),
            self.box(body, gap="24px", maxWidth="896px", margin="0 auto", padding="24px 20px"),
        ]
        return {
            "componentId": "root", "componentName": "div", "blockName": "body",
            "originalElement": "body",
            "baseStyles": {"display": "flex", "flexDirection": "column", "flexShrink": 0,
                           "width": "inherit", "overflowX": "hidden", "height": "100%"},
            "children": children,
        }


def _page_record(who):
    spec = SPECS[who.key]
    title = "%s home" % who.title
    return {
        "doctype": "Studio Page",
        "name": title.replace(" ", "_").replace("-", "_").lower(),
        "page_name": who.home_page,
        "page_title": title,
        "route": "/" + who.key,
        "studio_app": APP,
        "published": 1,
        "allow_guest": 0,
        "is_standard": 1,
        "frappe_app": "chatnext_plm",
        "modified": MODIFIED,
        "blocks": [_Page().tree(who.title, spec)],
        "resources": [
            {"doctype": "Studio Page Resource", "idx": i, "resource_name": name,
             "resource_type": "API Resource", "url": API + method, "method": "GET",
             "params": json.dumps(params) if params else None, "auto": 1}
            for i, (name, (method, params)) in enumerate(spec["resources"].items(), 1)],
        "variables": [
            {"doctype": "Studio Page Variable", "idx": i, "variable_name": name,
             "variable_type": kind,
             "initial_value": json.dumps(value) if kind == "String" else value}
            for i, (name, kind, value) in enumerate(spec.get("variables", []), 1)],
    }


def files():
    """{path relative to the repository root: file content}."""
    app = {
        "doctype": "Studio App", "name": APP, "app_name": APP, "app_title": "Chatnext PLM",
        "route": APP, "app_home": persona.BY_KEY["viewer"].home_page, "is_standard": 1,
        "frappe_app": "chatnext_plm", "show_on_desktop": 1, "modified": MODIFIED,
    }
    records = {"studio/%s/%s.json" % (APP, APP): app}
    for who in persona.PERSONAS:
        page = _page_record(who)
        records["studio/%s/studio_page/%s/%s.json" % (APP, page["name"], page["name"])] = page
    return {path: json.dumps(r, indent=1, sort_keys=True) + "\n" for path, r in records.items()}
