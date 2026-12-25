# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Released assemblies that still use a superseded component revision."""
import frappe

from chatnext_plm.chatnext_plm import bom_data

COLUMNS = (
    ("bom", "BOM", "Link", "PLM BOM", 160),
    ("assembly", "Assembly", "Link", "PLM Item Revision", 140),
    ("assembly_title", "Assembly Title", "Data", None, 220),
    ("component", "Superseded Component", "Link", "PLM Item Revision", 180),
    ("component_title", "Component Title", "Data", None, 220),
    ("qty", "Qty", "Float", None, 80),
    ("current_revision", "Current Revision", "Link", "PLM Item Revision", 160),
)


def _revisions(filters):
    return frappe.get_all(
        "PLM Item Revision", filters=filters, fields=["name", "part_number", "state"],
        limit_page_length=0)


def execute(filters=None):
    columns = [dict(fieldname=f, label=l, fieldtype=t, options=o, width=w) for f, l, t, o, w in COLUMNS]
    frappe.has_permission("PLM BOM", "read", throw=True)
    boms = {b["name"]: b["item_revision"] for b in frappe.get_list(
        "PLM BOM", filters={"state": "Released"}, fields=["name", "item_revision"],
        limit_page_length=0)}
    lines = frappe.get_all(
        "PLM BOM Line", filters={"parent": ["in", list(boms) or [""]], "parenttype": "PLM BOM",
                                 "component_type": "PLM Item Revision"},
        fields=["parent", "component", "qty"], limit_page_length=0)
    wanted = sorted(set(boms.values()) | {line["component"] for line in lines})
    revisions = {r["name"]: r for r in _revisions({"name": ["in", wanted or [""]]})}
    stale = [line for line in lines
             if revisions.get(line["component"], {}).get("state") == "Obsolete"
             and revisions.get(boms[line["parent"]], {}).get("state") != "Obsolete"]
    parts = sorted({revisions[line["component"]]["part_number"] for line in stale})
    current = {r["part_number"]: r["name"] for r in _revisions(
        {"part_number": ["in", parts or [""]], "state": "Released"})}
    # A part the caller may not open keeps its line, which the BOM shows, but not its title.
    titles = bom_data.component_titles([{"component": name} for name in wanted])
    data = []
    for line in sorted(stale, key=lambda line: (line["parent"], line["component"])):
        component, assembly = revisions[line["component"]], boms[line["parent"]]
        data.append({
            "bom": line["parent"], "assembly": assembly,
            "assembly_title": titles.get(assembly),
            "component": line["component"], "component_title": titles.get(line["component"]),
            "qty": line["qty"], "current_revision": current.get(component["part_number"])})
    return columns, data
