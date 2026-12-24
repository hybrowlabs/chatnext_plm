# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

"""Framework-free ECO impact analysis.

Inputs are plain dicts (as returned by frappe.get_all); the Frappe-facing
loader lives in chatnext_plm/chatnext_plm/impact.py.
"""

from chatnext_plm.logic.open_work import SUBMITTED_OPEN_STATUSES

OPEN_WORK_ORDER_STATES = SUBMITTED_OPEN_STATUSES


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


def build_impact(eco_item_codes, work_orders, bins, bom_components=None, affected_boms=()):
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
    return {
        "open_work_orders": [
            {k: wo.get(k) for k in ("name", "production_item", "bom_no", "status", "qty", "produced_qty")}
            for wo in wos
        ],
        "stock": stock_by_item(bins, codes + comp_codes),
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
        lines.append("  - %s: %s (%s), %g remaining" % (wo["name"], wo["production_item"], wo["status"], remaining))
    lines.append("On-hand stock:")
    for code, qty in sorted(impact["stock"].items()):
        lines.append("  - %s: %g" % (code, qty))
    for section in impact.get("extensions") or []:
        lines.append("%s:" % section["title"])
        lines.extend("  - %s" % line for line in section["lines"])
    return "\n".join(lines)
