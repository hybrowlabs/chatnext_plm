# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

"""Framework-free row builders for the open-ECO and superseded-BOM reports."""

from chatnext_plm.logic.eco_logic import asked_on, current_rows, waiting_since

OPEN_ECO_STATES = ("Draft", "Submitted", "In Approval", "Approved")
#: Submitted Subcontracting Orders with parts to receive. ERPNext refuses the receipt if the BOM is not active.
OPEN_SUBCONTRACTING_STATUSES = ("Open", "Partially Received", "Material Transferred", "Partial Material Transferred")
#: Submitted Work Orders that still have production to do. ERPNext moves a
#: not-started order to one of the "Reserved" statuses when stock is reserved.
IN_PROCESS = "In Process"
SUBMITTED_OPEN_STATUSES = ("Not Started", IN_PROCESS, "Stock Reserved", "Stock Partially Reserved")
#: Submitted Work Orders that can still be manufactured. A Stopped one can be resumed, and ERPNext
#: then refuses a BOM that is not active.
NEEDS_BOM_STATUSES = SUBMITTED_OPEN_STATUSES + ("Stopped",)
OPEN_WORK_ORDER_STATUSES = ("Draft",) + SUBMITTED_OPEN_STATUSES
#: Production Plans that can still make Work Orders.
OPEN_PLAN_STATUSES = ("Draft", "Submitted", "Not Started", "Material Requested", IN_PROCESS)


def open_eco_rows(ecos, now):
    """ecos: [{name, title, state, priority, requested_by, modified (datetime)}].
    Returns rows for ECOs not yet Released/Rejected/Cancelled with age in days,
    oldest first."""
    rows = []
    for e in ecos:
        if e.get("state") not in OPEN_ECO_STATES:
            continue
        rows.append({
            "eco": e["name"], "title": e.get("title"), "state": e["state"],
            "priority": e.get("priority"), "requested_by": e.get("requested_by"),
            "age_days": max(0, int((now - waiting_since(e)).total_seconds() // 86400)),
        })
    return sorted(rows, key=lambda r: (-r["age_days"], r["eco"]))


def superseded_boms(boms, revisions):
    """Names of the PLM BOMs that are Obsolete, or whose revision has been replaced.

    boms: [{name, state, item_revision}]
    revisions: every revision of their parts, [{name, part_number, state}]
    """
    released = {r["part_number"] for r in revisions if r["state"] == "Released"}
    replaced = {r["name"] for r in revisions
                if r["state"] == "Obsolete" and r["part_number"] in released}
    return {b["name"] for b in boms
            if b["state"] == "Obsolete" or b.get("item_revision") in replaced}


def superseded_work_orders(work_orders, erp_bom_to_plm, superseded):
    """Open Work Orders built from the ERPNext BOM of a superseded PLM BOM.

    work_orders: [{name, production_item, bom_no, status, qty}]
    erp_bom_to_plm: {erpnext BOM name: PLM BOM name}
    superseded: names of PLM BOMs, see superseded_boms
    """
    rows = []
    for wo in work_orders:
        if wo.get("status") not in OPEN_WORK_ORDER_STATUSES:
            continue
        plm = erp_bom_to_plm.get(wo.get("bom_no"))
        if plm in superseded:
            rows.append({"work_order": wo["name"], "production_item": wo.get("production_item"),
                         "bom_no": wo["bom_no"], "plm_bom": plm, "status": wo["status"],
                         "qty": wo.get("qty")})
    return sorted(rows, key=lambda r: r["work_order"])


def lines_to_order(items, sub_assemblies):
    """The Production Plan lines that have a BOM and quantity without a submitted order.

    items, sub_assemblies: rows of the two tables of the plans, with their ``parent``.
    """
    rows = [(i, i.get("item_code"), i.get("planned_qty")) for i in items]
    # A sub-assembly that is requested from stock is not made from its BOM.
    rows += [(s, s.get("production_item"), s.get("qty")) for s in sub_assemblies
             if s.get("type_of_manufacturing") != "Material Request"]
    lines = [{"production_plan": row["parent"], "production_item": item, "bom_no": row.get("bom_no"),
              "qty": round((qty or 0) - (row.get("ordered_qty") or 0), 6)} for row, item, qty in rows]
    return [line for line in lines if line["bom_no"] and line["qty"] > 0]


def superseded_plan_lines(lines, statuses, erp_bom_to_plm, superseded):
    """The lines of ``lines_to_order`` on the ERPNext BOM of a superseded PLM BOM.

    statuses: {Production Plan: status}
    """
    rows = [dict(line, plm_bom=erp_bom_to_plm[line["bom_no"]], status=statuses[line["production_plan"]])
            for line in lines if erp_bom_to_plm.get(line["bom_no"]) in superseded]
    return sorted(rows, key=lambda r: (r["production_plan"], r["production_item"], r["bom_no"]))


def aging_approval_rows(ecos, approvals, now, min_days=0):
    """One row per Pending approval of an ECO in approval, longest wait first.

    ecos: [{name, title, eco_type, priority, state, submitted_on, modified}]
    approvals: [{parent, approver_role, user, decision, stage, decided_on}]
    """
    by_eco = {}
    for a in approvals:
        by_eco.setdefault(a["parent"], []).append(a)
    rows = []
    for eco in ecos:
        if eco.get("state") != "In Approval":
            continue
        found = by_eco.get(eco["name"], [])
        days = max(0, int((now - asked_on(eco, found)).total_seconds() // 86400))
        if days < min_days:
            continue
        for a in current_rows(found):
            rows.append({
                "eco": eco["name"], "title": eco.get("title"), "eco_type": eco.get("eco_type"),
                "priority": eco.get("priority"), "approver_role": a.get("approver_role"),
                "user": a.get("user"), "submitted_on": eco.get("submitted_on"), "days_waiting": days,
            })
    return sorted(rows, key=lambda r: (-r["days_waiting"], r["eco"]))


def share_status(share, revision, with_file):
    """How far a supplier is with a share. Only a Released revision with a file can be confirmed.

    with_file: the names of the revisions that have a file for the supplier.
    """
    if share.get("acknowledged"):
        return "Confirmed"
    if revision.get("state") != "Released":
        return "Replaced"
    return "Not confirmed" if revision["name"] in with_file else "No file yet"


def outdated_share_rows(shares, revisions):
    """One row per supplier and part where a shared revision is Obsolete and the
    part's current Released revision has not been shared with that supplier.

    shares: [{user, item_revision, acknowledged}]; revisions: every revision of
    the shared parts, [{name, part_number, revision, title, state, released_on}].
    """
    by_name = {r["name"]: r for r in revisions}
    current = {r["part_number"]: r for r in revisions if r.get("state") == "Released"}
    given = {(s["user"], s["item_revision"]) for s in shares}
    latest = {}
    for share in shares:
        old = by_name.get(share["item_revision"])
        new = current.get(old["part_number"]) if old else None
        if not new or old.get("state") != "Obsolete" or (share["user"], new["name"]) in given:
            continue
        key = (share["user"], old["part_number"])
        kept = latest.get(key)
        if not kept or str(old.get("released_on") or "") > str(kept[0].get("released_on") or ""):
            latest[key] = (old, new, share)
    return [
        {"user": user, "part_number": part, "title": new.get("title"),
         "shared_revision": old["name"], "confirmed": 1 if share.get("acknowledged") else 0,
         "has": old.get("revision"), "current": new.get("revision"),
         "current_revision": new["name"], "released_on": new.get("released_on")}
        for (user, part), (old, new, share) in sorted(latest.items())]
