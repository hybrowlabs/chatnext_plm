# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

"""Framework-free ECO impact analysis.

Inputs are plain dicts (as returned by frappe.get_all); the Frappe-facing
loader lives in chatnext_plm/chatnext_plm/impact.py.
"""

import json

from chatnext_plm.logic.numbers import quantity
from chatnext_plm.logic.open_work import SUBMITTED_OPEN_STATUSES

OPEN_WORK_ORDER_STATES = SUBMITTED_OPEN_STATUSES
#: Submitted orders with something still to receive or to deliver. ERPNext shows "To Pay" instead
#: while a requested advance payment is open, whatever has arrived; the lines tell what is left.
OPEN_PURCHASE_ORDER_STATES = ("To Receive and Bill", "To Receive", "To Pay", "On Hold")
OPEN_SALES_ORDER_STATES = ("To Deliver and Bill", "To Deliver", "To Pay", "On Hold")


def affected_item_codes(eco_items, resolve_item=None):
    """Item codes touched by an ECO. eco_items are rows with
    item_revision_from / item_revision_to; resolve_item maps a revision
    name to its ERPNext item code (default: identity)."""
    resolve = resolve_item or (lambda x: x)
    codes = []
    for row in eco_items:
        for key in ("item_revision_from", "item_revision_to"):
            rev = row.get(key)
            code = resolve(rev) if rev else None
            if code and code not in codes:
                codes.append(code)
    return codes


def open_work_orders(work_orders, affected_items, affected_boms=()):
    """Open Work Orders whose produced item or BOM is affected."""
    items, boms = set(affected_items), set(affected_boms)
    out = []
    for wo in work_orders:
        if wo.get("status") not in OPEN_WORK_ORDER_STATES:
            continue
        if wo.get("production_item") in items or wo.get("bom_no") in boms:
            out.append(wo)
    return out


def stock_by_item(bins, item_codes):
    """Sum on-hand (actual_qty) per item across warehouses."""
    wanted = set(item_codes)
    totals = {c: 0.0 for c in item_codes}
    for b in bins:
        code = b.get("item_code")
        if code in wanted:
            totals[code] += float(b.get("actual_qty") or 0)
    return totals


def stock_places(bins, code):
    """[(warehouse, quantity)] of one item, the fullest first and empty ones left out."""
    found = [(b.get("warehouse"), float(b.get("actual_qty") or 0)) for b in bins if b.get("item_code") == code]
    return sorted([place for place in found if place[0] and place[1]], key=lambda place: (-place[1], place[0]))


def pending_by_item(lines, done_field):
    """{item: (orders, stock quantity still open)} of purchase or sales order lines."""
    found = {}
    for line in lines:
        left = float(line.get("qty") or 0) - float(line.get(done_field) or 0)
        if left > 0:
            orders, qty = found.get(line["item_code"], (set(), 0.0))
            found[line["item_code"]] = (orders | {line["parent"]}, qty + left * float(line.get("conversion_factor") or 1))
    return {code: (len(orders), qty) for code, (orders, qty) in found.items()}


def build_impact(eco_item_codes, work_orders, bins, bom_components=None, affected_boms=(),
                 purchase_lines=(), sales_lines=()):
    """Assemble the impact summary dict.

    bom_components: optional {item_code: [component codes]} so stock of
    components is reported too.
    """
    codes = list(eco_item_codes)
    comp_codes = []
    for c in codes:
        for comp in (bom_components or {}).get(c, ()):
            if comp not in codes and comp not in comp_codes:
                comp_codes.append(comp)
    wos = open_work_orders(work_orders, codes, affected_boms)
    stock = stock_by_item(bins, codes + comp_codes)
    purchases = pending_by_item(purchase_lines, "received_qty")
    sales = pending_by_item(sales_lines, "delivered_qty")
    rows = []
    for code in codes + comp_codes:
        own = [wo for wo in wos if wo.get("production_item") == code]
        rows.append({
            "item": code, "component": code in comp_codes, "stock": stock[code],
            "warehouses": stock_places(bins, code),
            # Work orders are read for the affected items only, not for their components.
            "work": None if code in comp_codes else (
                len(own), sum(float(w.get("qty") or 0) - float(w.get("produced_qty") or 0) for w in own)),
            "purchase": purchases.get(code, (0, 0.0)),
            "sales": sales.get(code, (0, 0.0)),
        })
    return {
        "rows": rows,
        "open_work_orders": [
            {k: wo.get(k) for k in ("name", "production_item", "bom_no", "status", "qty", "produced_qty")}
            for wo in wos
        ],
        "stock": stock,
        "has_blockers": bool(wos),
        "item_count": len(codes),
    }


def format_summary(impact):
    """Plain-text impact_summary for the ECO form / approval request."""
    lines = ["Affected items: %d" % impact["item_count"]]
    wos = impact["open_work_orders"]
    lines.append("Open work orders: %d" % len(wos))
    for wo in wos:
        remaining = float(wo.get("qty") or 0) - float(wo.get("produced_qty") or 0)
        lines.append("  - %s: %s (%s), %s remaining" % (
            wo["name"], wo["production_item"], wo["status"], quantity(remaining)))
    lines.append("On-hand stock:%s" % ("" if impact["stock"] else " none"))
    for code, qty in sorted(impact["stock"].items()):
        lines.append("  - %s: %s" % (code, quantity(qty)))
    for field, title in (("purchase", "On open purchase and subcontracting orders"), ("sales", "On open sales orders")):
        found = [(r["item"], r[field]) for r in impact.get("rows") or [] if r[field][0]]
        lines.append("%s:%s" % (title, "" if found else " none"))
        lines.extend("  - %s: %s" % (code, _orders(value)) for code, value in sorted(found))
    for section in impact.get("extensions") or []:
        lines.append("%s:" % section["title"])
        lines.extend("  - %s" % line for line in section["lines"])
    return "\n".join(lines)


def _orders(value):
    """(orders, quantity) as "120 in 2 orders"."""
    count, qty = value
    return "%s in %d order%s" % (quantity(qty), count, "" if count == 1 else "s") if count else "None"


def _amount(value, unit):
    """A table cell: the quantity to read first, and the words beside it."""
    if value is None:
        return {"qty": "", "note": "Not checked"}
    count, qty = value
    if not count:
        return {"qty": "", "note": "None"}
    return {"qty": " ".join(filter(None, [quantity(qty), unit])),
            "note": "%d open" % count}


def _on_hand(row):
    if not row["stock"]:
        return {"qty": "", "note": "None"}
    places = row.get("warehouses") or []
    note = places[0][0] if len(places) == 1 else ", ".join("%s %s" % (name, quantity(qty)) for name, qty in places)
    return {"qty": " ".join(filter(None, [quantity(row["stock"]), row.get("uom")])), "note": note}


def impact_table(impact_json):
    """What the review and change pages show: a row per item, and the add-ins' lines."""
    stored = json.loads(impact_json or "{}")
    rows = [{
        "item": r["item"], "title": r.get("title") or r["item"],
        "about": " · ".join(filter(None, [r["item"], "component" if r["component"] else ""])),
        "stock": _on_hand(r),
        # Work orders are not looked up for a component, which is not the same as none.
        **{field: _amount(r[field], r.get("uom")) for field in ("work", "purchase", "sales")},
    } for r in stored.get("rows") or []]
    extra = "\n".join(line for section in stored.get("extensions") or []
                      for line in ["%s:" % section["title"], *section["lines"]])
    return {"rows": rows, "extra": extra}
