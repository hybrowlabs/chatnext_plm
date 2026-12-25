# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""Deterministic synthetic data for tests and demos (framework-free).

``build_dataset(seed)`` returns plain dicts keyed by DocType name, shaped like
docs/02-data-model.md. Everything is invented: part numbers ``PN-xxxx``,
users ``*@example.com``. ``load(frappe_module)`` inserts it on a real site
and is idempotent (existing names are skipped).
"""

from __future__ import annotations

import random

from chatnext_plm.logic.bom_types import bom_name
from chatnext_plm.logic.revision import make_name, next_revision

USERS = {
    "engineer": "eng.synthetic@example.com",
    "approver": "approver.synthetic@example.com",
    "manager": "manager.synthetic@example.com",
}

_NOUNS = ["Bracket", "Housing", "Shaft", "Bearing", "Gasket", "Cover", "Bolt", "Plate",
          "Clamp", "Spring", "Valve", "Bushing", "Flange", "Pin", "Washer"]
_ADJ = ["Steel", "Alloy", "Fine", "Heavy", "Light", "Sealed", "Coated", "Mini"]


def build_dataset(seed: int = 1, assemblies: int = 3, parts_per_assembly: int = 4) -> dict:
    """Return ``{doctype: [record, ...]}``; same seed gives identical output."""
    rng = random.Random(seed)
    data: dict[str, list] = {
        "PLM ECO Type": [], "PLM Item Revision": [], "PLM BOM": [],
        "PLM Document": [], "PLM ECO": [],
    }
    data["PLM ECO Type"].append({
        "name": "Design Change", "approver_roles": ["PLM Approver"],
        "requires_impact_analysis": 1, "auto_release": 0})
    data["PLM ECO Type"].append({
        "name": "Document Only", "approver_roles": ["PLM Approver"],
        "requires_impact_analysis": 0, "auto_release": 1})

    counter = 0

    def new_part(title_hint=None):
        nonlocal counter
        counter += 1
        title = title_hint or "%s %s" % (rng.choice(_ADJ), rng.choice(_NOUNS))
        return "PN-%04d" % counter, title

    def revision(pn, title, rev, state, prev=None):
        rec = {
            "name": make_name(pn, rev), "part_number": pn, "revision": rev,
            "title": title, "item_group": "Products", "stock_uom": "Nos",
            "state": state, "previous_revision": prev,
            "sync_status": "Not Synced",
        }
        data["PLM Item Revision"].append(rec)
        return rec["name"]

    for _ in range(assemblies):
        apn, atitle = new_part("Assembly %s" % rng.choice(_NOUNS))
        lines = []
        for seq in range(1, parts_per_assembly + 1):
            ppn, ptitle = new_part()
            comp = revision(ppn, ptitle, "A", "Released")
            lines.append({"component": comp, "qty": float(rng.randint(1, 8)),
                          "uom": "Nos", "scrap_percent": float(rng.choice([0, 0, 2, 5])),
                          "sequence": seq * 10, "is_phantom": 0})
        a_a = revision(apn, atitle, "A", "Obsolete")
        a_b = revision(apn, atitle, next_revision("A"), "Released", prev=a_a)
        data["PLM BOM"].append({
            "name": bom_name(a_b, "Manufacturing"), "item_revision": a_b, "bom_type": "Manufacturing",
            "quantity": 1.0, "state": "Released", "lines": lines})
        a_c = revision(apn, atitle, next_revision("B"), "Draft", prev=a_b)
        data["PLM BOM"].append({
            "name": bom_name(a_c, "Manufacturing"), "item_revision": a_c, "bom_type": "Manufacturing",
            "quantity": 1.0, "state": "Draft",
            "lines": [dict(l, qty=l["qty"] + 1) if i == 0 else dict(l)
                      for i, l in enumerate(lines[:-1])]})
        data["PLM Document"].append({
            "doc_number": "DOC-%s" % apn, "title": "%s drawing" % atitle,
            "doc_type": "Drawing", "version": 2, "state": "Released",
            "external_visible": 0, "checked_out_by": None})
        data["PLM ECO"].append({
            "title": "Update %s to rev C" % apn, "eco_type": "Design Change",
            "priority": rng.choice(["Low", "Medium", "High"]),
            "requested_by": USERS["engineer"], "state": "Draft",
            "affected_items": [{"item_revision_from": a_b, "item_revision_to": a_c,
                                "change_description": "Reduce component count",
                                "disposition_of_stock": "Use as is"}]})
    return data


# Fields that identify a record whose name is assigned by the site.
NATURAL_KEYS = {"PLM Document": "doc_number", "PLM ECO": "title"}


def load(frappe, data: dict | None = None) -> dict:
    """Insert *data* using the ``frappe`` module passed in; skip existing."""
    data = data or build_dataset()
    created: dict[str, int] = {}
    for doctype in ("PLM ECO Type", "PLM Item Revision", "PLM BOM", "PLM Document", "PLM ECO"):
        for rec in data.get(doctype, []):
            rec = dict(rec, doctype=doctype)
            if doctype == "PLM ECO Type":
                rec["type_name"] = rec.pop("name")
                rec["approver_roles"] = [{"role": r} for r in rec["approver_roles"]]
                existing = frappe.db.exists(doctype, rec["type_name"])
            elif doctype in NATURAL_KEYS:
                key = NATURAL_KEYS[doctype]
                existing = frappe.db.exists(doctype, {key: rec[key]})
            elif doctype == "PLM BOM":
                # By what it is for: earlier demo BOMs are named without a type code.
                existing = frappe.db.exists(doctype, {"item_revision": rec["item_revision"],
                                                      "bom_type": rec["bom_type"]})
            else:
                existing = frappe.db.exists(doctype, rec["name"])
            if existing:
                continue
            # The demo creates no users, so keep a requester only if the account exists.
            if rec.get("requested_by") and not frappe.db.exists("User", rec["requested_by"]):
                del rec["requested_by"]
            # A site only accepts new records as Draft without lineage; both are written afterwards.
            state = rec.pop("state", None)
            after = {"state": state} if state and state != "Draft" else {}
            # Writing the state directly skips the release hook, which stamps this date.
            if doctype == "PLM Item Revision" and after:
                after["released_on"] = frappe.utils.now_datetime()
            if rec.get("previous_revision"):
                after["previous_revision"] = rec.pop("previous_revision")
            doc = frappe.get_doc(rec)
            doc.flags.plm_internal = True  # the dataset carries whole revision histories
            doc.insert(ignore_permissions=True)
            if after:
                frappe.db.set_value(doctype, doc.name, after)
            created[doctype] = created.get(doctype, 0) + 1
    return created


def attach_models(frappe, data: dict | None = None) -> int:
    """Give each demo assembly with a BOM a checked-in 3D model; skip those that have one.

    Its parts carry the names of the BOM lines, so that a picked line lights up.
    """
    from chatnext_plm.demo.model import bracket_glb

    made = 0
    for bom in (data or build_dataset())["PLM BOM"]:
        revision = bom["item_revision"]
        number = "CAD-%s" % revision
        released = bom["state"] == "Released"
        if frappe.db.exists("PLM Document", {"doc_number": number}):
            continue
        document = frappe.get_doc({"doctype": "PLM Document", "doc_number": number,
                                   "title": "%s model" % revision, "doc_type": "Drawing",
                                   "external_visible": int(released)}).insert()
        content = bracket_glb(revision, [line["component"] for line in bom["lines"]])
        file = frappe.get_doc({
            "doctype": "File", "file_name": "%s.glb" % revision.lower(), "content": content,
            "attached_to_doctype": document.doctype, "attached_to_name": document.name,
            "is_private": 1}).insert()
        document.check_out()
        document.check_in(file_url=file.file_url, comment="Demo model")
        if released:
            frappe.db.set_value("PLM Document", document.name, "state", "Released")
        # A Released revision takes no edits, so the link is added as a row of its own.
        frappe.get_doc({"doctype": "PLM Document Link", "parenttype": "PLM Item Revision",
                        "parentfield": "documents", "parent": revision,
                        "document": document.name}).insert(ignore_permissions=True)
        made += 1
    return made


def generate_demo_data():
    """Bench entry: ``bench execute chatnext_plm.demo.synthetic.generate_demo_data``."""
    import frappe

    result = load(frappe)
    result["3D models"] = attach_models(frappe)
    frappe.db.commit()
    return result
