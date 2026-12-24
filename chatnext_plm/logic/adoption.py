# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Framework-free planning for adopting existing ERPNext Items and BOMs.

Adoption creates revision ``A`` for every plain Item that PLM does not manage
yet, and a PLM BOM for each submitted ERPNext BOM, then links both ways. It is
re-runnable: anything already linked is skipped (docs/04 backlog B20).
"""

from chatnext_plm.logic.bom_types import bom_name
from chatnext_plm.logic.revision import make_name

FIRST_REVISION = "A"


def _skip(kind, name, reason):
    return {"doctype": kind, "name": name, "reason": reason}


def _bom_rank(bom):
    """Sort key: default BOM first, then active, then the latest name."""
    return (bool(bom.get("is_default")), bool(bom.get("is_active")), bom["name"])


def plan_adoption(items, boms, linked_items=None, linked_boms=None, existing_parts=None,
                  revisions_with_bom=None, limit=None):
    """Return the adoption plan.

    ``items``: ERPNext Item dicts. ``boms``: ERPNext BOM dicts with an
    ``items`` list. ``linked_items`` maps Item code -> existing PLM revision
    name; ``linked_boms`` is a set of ERPNext BOM names already adopted.
    ``existing_parts`` are part numbers PLM already holds and
    ``revisions_with_bom`` the revisions that already own a PLM BOM. ``limit``
    caps the number of new revisions; running again picks up the rest.

    PLM keeps one BOM per item revision, so only the preferred ERPNext BOM of
    an Item is adopted. A BOM waits for a later run while one of its
    components is still waiting to be adopted.

    Result: ``revisions`` and ``boms`` (PLM records to insert), ``links``
    (``{"Item": {code: rev}, "BOM": {name: plm_bom}}`` back-references to
    write) and ``skipped`` rows with reasons.
    """
    linked_items = dict(linked_items or {})
    linked_boms = set(linked_boms or ())
    existing_parts = set(existing_parts or ())
    with_bom = set(revisions_with_bom or ())
    out = {"revisions": [], "boms": [], "skipped": [], "links": {"Item": {}, "BOM": {}}}
    rev_of = dict(linked_items)
    deferred = set()

    for it in sorted(items, key=lambda i: i["item_code"]):
        code = it["item_code"]
        if it.get("plm_item_revision") or code in linked_items:
            out["skipped"].append(_skip("Item", code, "already managed by PLM"))
            continue
        if code in existing_parts:
            out["skipped"].append(_skip("Item", code, "part number already exists in PLM"))
            continue
        if it.get("has_variants") or it.get("variant_of"):
            out["skipped"].append(_skip("Item", code, "variants are not supported yet"))
            continue
        if not it.get("stock_uom") or not it.get("item_group"):
            out["skipped"].append(_skip("Item", code, "missing item group or UOM"))
            continue
        if limit is not None and len(out["revisions"]) >= limit:
            deferred.add(code)
            out["skipped"].append(_skip("Item", code, "over the batch limit; run again"))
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

    for b in sorted(boms, key=_bom_rank, reverse=True):
        reason = None
        lines = b.get("items") or []
        parent = rev_of.get(b["item"])
        waiting = sorted({l["item_code"] for l in lines} & deferred)
        if b.get("plm_bom") or b["name"] in linked_boms:
            reason = "already managed by PLM"
        elif b.get("docstatus") != 1:
            reason = "not submitted"
        elif not parent:
            reason = "parent item %s is not in PLM" % b["item"]
        elif parent in with_bom:
            reason = "%s already has a PLM BOM" % parent
        elif not lines or any((l.get("qty") or 0) <= 0 for l in lines):
            reason = "no lines, or a line without a positive quantity"
        elif any(l["item_code"] == b["item"] for l in lines):
            reason = "contains its own parent item"
        elif waiting:
            reason = "component %s is not adopted yet; run again" % waiting[0]
        if reason:
            out["skipped"].append(_skip("BOM", b["name"], reason))
            continue
        with_bom.add(parent)
        plm_name = bom_name(parent, "Manufacturing")  # must match the DocType naming rule
        out["boms"].append({
            "name": plm_name, "item_revision": parent, "bom_type": "Manufacturing",
            "quantity": b.get("quantity", 1) or 1,
            "state": "Released" if b.get("is_active") else "Obsolete",
            "lines": [_line(l, rev_of, (i + 1) * 10) for i, l in enumerate(lines)],
            "erpnext_bom": b["name"], "sync_status": "Synced", "adopted": 1,
        })
        out["links"]["BOM"][b["name"]] = plm_name
    return out


def _line(line, rev_of, sequence):
    """A PLM BOM line; components PLM does not manage stay plain Items."""
    code = line["item_code"]
    return {"component_type": "PLM Item Revision" if code in rev_of else "Item",
            "component": rev_of.get(code, code), "qty": line.get("qty", 1),
            "uom": line.get("uom"), "sequence": sequence}


def summarize(plan):
    return {"revisions": len(plan["revisions"]), "boms": len(plan["boms"]),
            "skipped": len(plan["skipped"])}
