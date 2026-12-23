# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Framework-free planning for adopting existing ERPNext Items and BOMs.

Adoption creates revision ``A`` for every plain Item that PLM does not manage
yet, and a PLM BOM for each submitted ERPNext BOM, then links both ways. It is
re-runnable: anything already linked is skipped (docs/04 backlog B20).
"""

from chatnext_plm.logic.revision import make_name

FIRST_REVISION = "A"


def _skip(kind, name, reason):
    return {"doctype": kind, "name": name, "reason": reason}


def plan_adoption(items, boms, linked_items=None, linked_boms=None):
    """Return the adoption plan.

    ``items``: ERPNext Item dicts. ``boms``: ERPNext BOM dicts with an
    ``items`` list. ``linked_items`` maps Item code -> existing PLM revision
    name; ``linked_boms`` is a set of ERPNext BOM names already adopted.

    Result: ``revisions`` and ``boms`` (PLM records to insert), ``links``
    (``{"Item": {code: rev}, "BOM": {name: plm_bom}}`` back-references to
    write) and ``skipped`` rows with reasons.
    """
    linked_items = dict(linked_items or {})
    linked_boms = set(linked_boms or ())
    out = {"revisions": [], "boms": [], "skipped": [], "links": {"Item": {}, "BOM": {}}}
    rev_of = dict(linked_items)

    for it in sorted(items, key=lambda i: i["item_code"]):
        code = it["item_code"]
        if it.get("plm_item_revision") or code in linked_items:
            out["skipped"].append(_skip("Item", code, "already managed by PLM"))
            continue
        if it.get("has_variants") or it.get("variant_of"):
            out["skipped"].append(_skip("Item", code, "variants are not supported yet"))
            continue
        if not it.get("stock_uom") or not it.get("item_group"):
            out["skipped"].append(_skip("Item", code, "missing item group or UOM"))
            continue
        name = make_name(code, FIRST_REVISION)
        out["revisions"].append({
            "name": name, "part_number": code, "revision": FIRST_REVISION,
            "title": it.get("item_name") or code, "description": it.get("description"),
            "item_group": it["item_group"], "stock_uom": it["stock_uom"],
            "state": "Obsolete" if it.get("disabled") else "Released",
            "erpnext_item": code, "sync_status": "Synced", "adopted": 1,
        })
        out["links"]["Item"][code] = name
        rev_of[code] = name

    for b in sorted(boms, key=lambda b: b["name"]):
        if b.get("plm_bom") or b["name"] in linked_boms:
            out["skipped"].append(_skip("BOM", b["name"], "already managed by PLM"))
            continue
        if b.get("docstatus") != 1:
            out["skipped"].append(_skip("BOM", b["name"], "not submitted"))
            continue
        parent = rev_of.get(b["item"])
        if not parent:
            out["skipped"].append(_skip("BOM", b["name"], "parent item %s is not in PLM" % b["item"]))
            continue
        lines = [{"component": rev_of.get(l["item_code"], l["item_code"]), "qty": l.get("qty", 1),
                  "uom": l.get("uom"), "scrap_percent": l.get("scrap", 0) or 0, "sequence": (i + 1) * 10}
                 for i, l in enumerate(b.get("items") or [])]
        plm_name = "BOM-%s" % parent
        taken = {x["name"] for x in out["boms"]}
        n = 1
        candidate = plm_name
        while candidate in taken:
            n += 1
            candidate = "%s-%d" % (plm_name, n)
        out["boms"].append({
            "name": candidate, "item_revision": parent, "bom_type": "Manufacturing",
            "quantity": b.get("quantity", 1) or 1,
            "state": "Released" if b.get("is_active") else "Obsolete",
            "lines": lines, "erpnext_bom": b["name"], "sync_status": "Synced", "adopted": 1,
        })
        out["links"]["BOM"][b["name"]] = candidate
    return out


def summarize(plan):
    return {"revisions": len(plan["revisions"]), "boms": len(plan["boms"]),
            "skipped": len(plan["skipped"])}
