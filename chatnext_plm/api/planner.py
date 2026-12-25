# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
import datetime

import frappe

from chatnext_plm.api import manager
from chatnext_plm.api.guard import now, parsed, readable_refusals, require_names, require_roles, today_date
from chatnext_plm.chatnext_plm import notifications
from chatnext_plm.chatnext_plm.report.plm_superseded_bom_work_orders import (
    plm_superseded_bom_work_orders as old_bom_report,
)
from chatnext_plm.logic import eco_logic, persona
from chatnext_plm.logic.numbers import quantity
from chatnext_plm.logic.open_work import IN_PROCESS, SUBMITTED_OPEN_STATUSES

ROLES = ("PLM Planner",)
#: Lines the home draws; its counts are always of all of them.
LINES_SHOWN = 100


def _values(doctype, names, field):
    """{name: value of the field} for the records that exist."""
    rows = frappe.get_all(doctype, filters={"name": ["in", [n for n in names if n] or [""]]},
                          fields=["name", field])
    return {row["name"]: row[field] for row in rows}


def _impact(ecos=None):
    filters = {"state": ["in", list(persona.ECO_OPEN_STATES)]}
    if ecos:
        filters["name"] = ["in", ecos]
    found = {name: i for i, name in enumerate(
        frappe.get_list("PLM ECO", filters=filters, pluck="name"))}
    lines = frappe.get_all(
        "PLM ECO Item", filters={"parent": ["in", list(found) or [""]], "parenttype": "PLM ECO"},
        fields=["name", "parent", "item_revision_from", "disposition_of_stock"], order_by="idx")
    part_numbers = _values("PLM Item Revision", [r["item_revision_from"] for r in lines],
                           "part_number")
    items = [dict(eco=r["parent"], row=r["name"], item_code=part_numbers[r["item_revision_from"]],
                  disposition_of_stock=r["disposition_of_stock"])
             for r in sorted(lines, key=lambda r: found[r["parent"]])
             if part_numbers.get(r["item_revision_from"])]
    codes = [i["item_code"] for i in items]
    if not codes:
        return []
    wos = frappe.get_all("Work Order", filters={"production_item": ["in", codes],
                                                "status": ["in", list(SUBMITTED_OPEN_STATUSES)]},
                         fields=["production_item"])
    bins = frappe.get_all("Bin", filters={"item_code": ["in", codes]},
                          fields=["item_code", "actual_qty"])
    rows = persona.summarise_impact(items, wos, bins)
    for row, it in zip(rows, items):
        row["row"] = it["row"]
    return rows


@frappe.whitelist()
def get_impact_table():
    require_roles(*ROLES)
    return _impact()


@frappe.whitelist()
def get_upcoming_releases():
    """Open change orders that carry an effective date, earliest first."""
    require_roles(*ROLES)
    ecos = manager._dated_changes({"state": ["in", list(persona.ECO_OPEN_STATES)],
                                  "effective_date": ["is", "set"]})
    return sorted(ecos, key=lambda e: str(e["effective_date"]))


def _reads_work_orders():
    """Work Orders need an ERPNext role besides PLM Planner."""
    return bool(frappe.has_permission("Work Order", "read"))


@frappe.whitelist()
def get_planner_home():
    """Counts per kind and the affected lines of open changes, with their titles.

    Changes that still need a decision come first, so the limit never hides one behind a
    decided one.
    """
    require_roles(*ROLES)
    lines = _impact()
    undecided = {line["eco"] for line in lines if not line["disposition"]}
    changes = sorted(lines, key=lambda line: line["eco"] not in undecided)[:LINES_SHOWN]
    titles = {r["name"]: r["title"] for r in frappe.get_list(
        "PLM ECO", filters={"name": ["in", [c["eco"] for c in changes]]},
        fields=["name", "title"])}
    units = _values("Item", [c["item_code"] for c in changes], "stock_uom")
    for change in changes:
        change["title"] = titles.get(change["eco"])
        change["uom"] = units.get(change["item_code"])
    today = datetime.date.fromisoformat(str(frappe.utils.getdate()))
    week_end = str(today + datetime.timedelta(days=7))
    return {
        "needs_decision": len(undecided),
        # None, not 0, when the caller cannot see Work Orders at all.
        "on_old_bom": len(old_bom_report.execute()[1]) if _reads_work_orders() else None,
        "due_this_week": sum(str(e["effective_date"]) <= week_end for e in get_upcoming_releases()),
        "changes": changes,
        "changes_total": len(lines),
    }


@frappe.whitelist()
def get_impact(eco):
    """Stock by warehouse and open Work Orders for each line of one open change."""
    require_roles(*ROLES)
    require_names(eco)
    found = frappe.get_list(
        "PLM ECO", filters={"name": eco, "state": ["in", list(persona.ECO_OPEN_STATES)]},
        fields=["name", "title", "state", "effective_date"])
    if not found:
        frappe.throw(frappe._("Unknown or closed ECO"))
    visible = _reads_work_orders()
    items, rows = [], []
    for line in frappe.get_all(
            "PLM ECO Item", filters={"parent": eco, "parenttype": "PLM ECO"},
            fields=["name", "item_revision_from", "disposition_of_stock"], order_by="idx"):
        part = frappe.db.get_value("PLM Item Revision", line["item_revision_from"],
                                   ["part_number", "revision"], as_dict=True)
        if not part:
            continue
        code = part["part_number"]
        stock = frappe.get_all("Bin", filters={"item_code": code},
                               fields=["warehouse", "actual_qty"], order_by="warehouse")
        orders = frappe.get_list(
            "Work Order", filters={"production_item": code,
                                   "status": ["in", list(SUBMITTED_OPEN_STATUSES)]},
            fields=["name", "qty", "produced_qty", "status"], order_by="name") if visible else []
        item = {
            "row": line["name"], "item_code": code, "revision": part["revision"],
            "disposition": line["disposition_of_stock"] or "",
            "uom": frappe.db.get_value("Item", code, "stock_uom"),
            "stock": [{"warehouse": b["warehouse"], "qty": b["actual_qty"]}
                      for b in stock if b["actual_qty"]],
            "work_orders": orders,
        }
        items.append(item)
        rows += _where(item)
    return dict(found[0], can_read_work_orders=visible, items=items, rows=rows)


def _where(item):
    """One table row per warehouse that holds the part and per open Work Order for it."""
    found = [(s["warehouse"], s["qty"], frappe._("on hand")) for s in item["stock"]]
    found += [(w["name"], w["qty"] - (w["produced_qty"] or 0), w["status"])
              for w in item["work_orders"]]
    part = "%s rev %s" % (item["item_code"], item["revision"])
    return [{"key": "%s %s" % (item["row"], where), "part": part, "where": where,
             "quantity": "%s %s" % (quantity(qty), item["uom"] or ""), "detail": detail}
            for where, qty, detail in found]


@frappe.whitelist()
def get_old_bom_work_orders():
    """Open Work Orders still on a replaced BOM: the report's rows, for the page."""
    require_roles(*ROLES)
    if not _reads_work_orders():
        return {"can_read_work_orders": False, "rows": []}
    rows = old_bom_report.execute()[1]
    planned = {w["name"]: w for w in frappe.get_list(
        "Work Order", filters={"name": ["in", [r["work_order"] for r in rows] or [""]]},
        fields=["name", "planned_start_date", "planned_end_date"], limit_page_length=0)}
    units = {i["name"]: i["stock_uom"] for i in frappe.get_all(
        "Item", filters={"name": ["in", [r["production_item"] for r in rows] or [""]]},
        fields=["name", "stock_uom"])}
    today = today_date()
    for row in rows:
        dates = planned.get(row["work_order"], {})
        start, end = (str(dates[f])[:10] if dates.get(f) else None
                      for f in ("planned_start_date", "planned_end_date"))
        row["name"] = row["work_order"]
        row["title"] = "%s · %s %s" % (row["work_order"], quantity(row["qty"] or 0),
                                       units.get(row["production_item"]) or "")
        # Without a planned end it stands on its first day.
        row["starts_on"], row["lands_on"] = start or end, end or start
        row["theme"], row["color"] = ("blue" if row["status"] == IN_PROCESS else "gray"), "blue"
        row["planned"] = " to ".join(
            persona.short_date(day, today) for day in sorted({d for d in (start, end) if d}))
    return {"can_read_work_orders": True, "rows": rows}


@frappe.whitelist(methods=["POST"])
def set_disposition(eco, row, disposition):
    """Planner may change only the stock disposition of an ECO line."""
    require_roles(*ROLES)
    require_names(eco, row)
    _decide(eco, {row: disposition})
    return {"eco": eco, "row": row, "disposition": disposition}


@frappe.whitelist(methods=["POST"])
def save_dispositions(eco, decisions):
    """Set the stock disposition of several lines of one ECO: all of them, or none.

    decisions is a list of {row, disposition}.
    """
    require_roles(*ROLES)
    decisions = parsed(decisions)
    if not isinstance(decisions, list) or not decisions or not all(
            isinstance(d, dict) and isinstance(d.get("row"), str) for d in decisions):
        frappe.throw(frappe._("Choose a stock decision first"))
    _decide(eco, {d["row"]: d.get("disposition") for d in decisions})
    return {"eco": eco, "decisions": decisions}


def _decide(eco, choices):
    """Write {line: disposition} on an open ECO. Everything is checked before the first write."""
    require_names(eco, *choices)
    with readable_refusals():
        for disposition in choices.values():
            persona.validate_disposition(disposition)
    # Locked, so the change cannot be released while the decision is written.
    state = frappe.db.get_value("PLM ECO", eco, "state", for_update=True)
    # Locked too: a plain read would miss what another planner decided while this one waited.
    lines = {line["name"]: line for line in frappe.db.get_values(
        "PLM ECO Item", {"parent": eco, "parenttype": "PLM ECO"},
        ["name", "item_revision_from", "disposition_of_stock"], as_dict=True, for_update=True)}
    if not set(choices) <= set(lines):
        frappe.throw(frappe._("Unknown ECO line"))
    if state in ("Released", "Cancelled"):
        frappe.throw(frappe._("The ECO is closed"))
    changed = [row for row in choices if lines[row]["disposition_of_stock"] != choices[row]]
    if not changed:
        return
    doc = frappe.get_doc("PLM ECO", eco)
    for row in changed:
        frappe.db.set_value("PLM ECO Item", row, "disposition_of_stock", choices[row])
        # set_value writes no Version entry, so the change is noted on the ECO.
        part = frappe.db.get_value("PLM Item Revision", lines[row]["item_revision_from"], "part_number")
        doc.add_comment("Info", "Stock disposition of %s changed from %s to %s" % (
            part or row, lines[row]["disposition_of_stock"] or "not set", choices[row]))
    # Frappe compares this stamp on save: a form opened earlier would put the old decision back.
    frappe.db.set_value("PLM ECO", eco, "modified", now())
    left = [dict(line, disposition_of_stock=choices.get(row, line["disposition_of_stock"]))
            for row, line in lines.items()]
    # Only the decision that settles the last line closes the question, so it is never closed twice.
    if eco_logic.stock_undecided(lines.values()) and not eco_logic.stock_undecided(left):
        notifications.close_stock_question(eco)


@frappe.whitelist()
def card_ecos_with_open_wos(filters=None):
    require_roles(*ROLES)
    return {"value": len({r["eco"] for r in _impact() if r["open_work_orders"]}), "fieldtype": "Int"}
