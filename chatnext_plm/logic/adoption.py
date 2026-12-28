# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Framework-free planning for adopting existing ERPNext Items and BOMs.

Adoption creates revision ``A`` for every Item that PLM does not manage yet,
templates before their variants, and a PLM BOM for each submitted ERPNext BOM, then links both ways. It is
re-runnable: anything already linked is skipped (docs/04 backlog B20).
"""

import json
from collections import Counter

from chatnext_plm.logic import variants
from chatnext_plm.logic.bom_types import bom_name
from chatnext_plm.logic.revision import make_name
from chatnext_plm.logic.revision_record import variant_view

FIRST_REVISION = "A"

#: Why a record is skipped: {cause: (short reason, what to correct)}.
CAUSES = {
    "managed": ("Already managed by PLM", "Nothing to do."),
    "part exists": ("Part number already in PLM",
                    "Delete the draft part with this number in PLM, or rename the Item."),
    "no attributes": ("Template has no attributes",
                      "Nothing to correct: PLM has no variants by manufacturer, only by attribute."),
    "no template": ("Template not Released in PLM",
                    "Select the Item Group of the template too, or correct or enable the template Item."),
    "bad variant": ("Variant does not fit its template", "Give the variant one value for each attribute of its template."),
    "incomplete": ("Item Group or unit missing", "Fill in the Item Group and the default unit of the Item."),
    "limit": ("Over the limit of this run", "Run the adoption again."),
    "not submitted": ("BOM is not submitted", "Submit the BOM."),
    "no parent": ("Item of the BOM is not in PLM", "Correct the Item first: it is skipped too."),
    "other BOM": ("Part already has a BOM in PLM", "Nothing to do: PLM keeps one BOM for each part."),
    "bad lines": ("Lines missing or without a quantity", "Give the BOM lines with a quantity above zero."),
    "own parent": ("BOM contains its own Item", "Remove the Item from its own BOM."),
    "waiting": ("Component is not adopted yet", "Run the adoption again."),
    "refused": ("Breaks a PLM rule", "Correct the record as the reason says, then run the adoption again."),
}


def skip(kind, name, cause, reason):
    return {"doctype": kind, "name": name, "cause": cause, "reason": reason}


def _bom_rank(bom):
    """Sort key: default BOM first, then active, then the latest name."""
    return (bool(bom.get("is_default")), bool(bom.get("is_active")), bom["name"])


def plan_adoption(items, boms, linked_items=None, linked_boms=None, existing_parts=None,
                  revisions_with_bom=None, limit=None, templates=None):
    """Return the adoption plan.

    ``items``: ERPNext Item dicts, with their ``attributes`` rows if they are
    templates or variants. ``templates`` maps the Item code of a template that
    PLM already has to its ``variant_view``. ``boms``: ERPNext BOM dicts with an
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
    templates = dict(templates or {})
    selected = {i["item_code"] for i in items}

    for it in sorted(items, key=lambda i: (bool(i.get("variant_of")), i["item_code"])):
        code = it["item_code"]
        if it.get("plm_item_revision") or code in linked_items:
            out["skipped"].append(skip("Item", code, "managed", "already managed by PLM"))
            continue
        if code in existing_parts:
            out["skipped"].append(skip("Item", code, "part exists", "part number already exists in PLM"))
            continue
        if not it.get("stock_uom") or not it.get("item_group"):
            out["skipped"].append(skip("Item", code, "incomplete", "missing item group or UOM"))
            continue
        if limit is not None and len(out["revisions"]) >= limit:
            deferred.add(code)
            out["skipped"].append(skip("Item", code, "limit", "over the batch limit; run again"))
            continue
        cause, reason = _variant_problem(it, templates, selected)
        if cause:
            out["skipped"].append(skip("Item", code, cause, reason))
            continue
        name = make_name(code, FIRST_REVISION)
        revision = {
            "name": name, "part_number": code, "revision": FIRST_REVISION,
            "title": it.get("item_name") or code, "description": it.get("description"),
            "item_group": it["item_group"], "stock_uom": it["stock_uom"],
            "state": "Obsolete" if it.get("disabled") else "Released",
            "erpnext_item": code, "sync_status": "Synced", "adopted": 1,
            **_variant_fields(it, templates),
        }
        out["revisions"].append(revision)
        if it.get("has_variants"):
            templates[code] = variant_view(revision)
        out["links"]["Item"][code] = name
        rev_of[code] = name

    for b in sorted(boms, key=_bom_rank, reverse=True):
        cause = reason = None
        lines = b.get("items") or []
        parent = rev_of.get(b["item"])
        waiting = sorted({l["item_code"] for l in lines} & deferred)
        if b.get("plm_bom") or b["name"] in linked_boms:
            cause, reason = "managed", "already managed by PLM"
        elif b.get("docstatus") != 1:
            cause, reason = "not submitted", "not submitted"
        elif not parent:
            cause, reason = "no parent", "parent item %s is not in PLM" % b["item"]
        elif parent in with_bom:
            cause, reason = "other BOM", "%s already has a PLM BOM" % parent
        elif not lines or any((l.get("qty") or 0) <= 0 for l in lines):
            cause, reason = "bad lines", "no lines, or a line without a positive quantity"
        elif any(l["item_code"] == b["item"] for l in lines):
            cause, reason = "own parent", "contains its own parent item"
        elif waiting:
            cause, reason = "waiting", "component %s is not adopted yet; run again" % waiting[0]
        if reason:
            out["skipped"].append(skip("BOM", b["name"], cause, reason))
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


def _variant_problem(item, templates, selected):
    """(cause, reason) why PLM cannot keep the variant setup of an Item, or (None, None).

    Checked here because a revision that breaks these rules could never get a next one.
    """
    if item.get("has_variants") and not item.get("attributes"):
        return "no attributes", "a template without attributes"
    if not item.get("variant_of"):
        return None, None
    code = item["variant_of"]
    template = templates.get(code)
    if not template:
        where = "skipped too" if code in selected else "not in this selection and not in PLM"
        return "no template", "its template %s is %s" % (code, where)
    if template["state"] != "Released":
        return "no template", "its template %s is %s in PLM" % (code, template["state"])
    errors = variants.validate_variant(variant_view(_variant_fields(item, templates)), template)
    return ("bad variant", " ".join(errors)) if errors else (None, None)


def _variant_fields(item, templates):
    """The variant setup as PLM stores it; empty for a plain Item."""
    rows = item.get("attributes") or []
    if item.get("has_variants"):
        return {"is_template": 1, "attributes": "\n".join(row["attribute"] for row in rows)}
    if item.get("variant_of"):
        return {"variant_of": templates[item["variant_of"]]["part_number"],
                "attribute_values": json.dumps({row["attribute"]: row["attribute_value"] for row in rows})}
    return {}


def _line(line, rev_of, sequence):
    """A PLM BOM line; components PLM does not manage stay plain Items."""
    code = line["item_code"]
    return {"component_type": "PLM Item Revision" if code in rev_of else "Item",
            "component": rev_of.get(code, code), "qty": line.get("qty", 1),
            "uom": line.get("uom"), "sequence": sequence,
            "is_phantom": 1 if line.get("is_phantom_item") else 0}


def summarize(plan):
    return {"revisions": len(plan["revisions"]), "boms": len(plan["boms"]),
            "skipped": len(plan["skipped"])}


def count_causes(skipped):
    """[{reason, count}] of the skipped rows, the most frequent first."""
    counts = Counter(row["cause"] for row in skipped)
    return [{"reason": CAUSES[cause][0], "count": count} for cause, count in counts.most_common()]


def to_correct(skipped):
    """The skipped rows without those PLM already manages, which every repeat run has."""
    return [row for row in skipped if row["cause"] != "managed"]


def examples(skipped, per_cause):
    """The first rows to correct of each cause, so that a frequent one does not hide the rest."""
    seen, rows = Counter(), []
    for row in to_correct(skipped):
        seen[row["cause"]] += 1
        if seen[row["cause"]] <= per_cause:
            rows.append(row)
    return rows


def skipped_table(skipped):
    """Rows for a CSV file of every skipped record, those to look at first."""
    rows = to_correct(skipped) + [row for row in skipped if row["cause"] == "managed"]
    return [["Type", "Name", "Reason", "What to correct"]] + [
        [_plain_cell(value) for value in (row["doctype"], row["name"], row["reason"], CAUSES[row["cause"]][1])]
        for row in rows]


def _plain_cell(value):
    """Spreadsheets run a cell that starts with one of these as a formula."""
    text = str(value)
    return "'" + text if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text
