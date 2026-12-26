# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Custom Field definitions added to ERPNext Item, BOM and BOM Item (docs/03 section 2).

Single source for ``fixtures/custom_field.json`` and ``install.py``.
"""

_COMMON = {"doctype": "Custom Field", "read_only": 1, "no_copy": 1, "allow_on_submit": 1,
           "module": "Chatnext PLM"}


def _f(dt, fieldname, label, fieldtype, insert_after, options=None, **extra):
    rec = dict(_COMMON, dt=dt, fieldname=fieldname, label=label, fieldtype=fieldtype,
               insert_after=insert_after, name="%s-%s" % (dt, fieldname))
    if options:
        rec["options"] = options
    rec.update(extra)
    return rec


#: A new version or an amendment of a BOM made in ERPNext stays the BOM of its PLM BOM.
_COPIED = {"no_copy": 0}


def custom_fields():
    return [
        _f("Item", "plm_section", "PLM", "Section Break", "description", collapsible=1,
           read_only=0, allow_on_submit=0),
        _f("Item", "plm_item_revision", "PLM Item Revision", "Link", "plm_section",
           options="PLM Item Revision", search_index=1),
        _f("Item", "plm_revision_label", "PLM Revision", "Data", "plm_item_revision"),
        _f("Item", "plm_lifecycle_state", "PLM State", "Data", "plm_revision_label"),
        _f("BOM", "plm_section", "PLM", "Section Break", "with_operations", collapsible=1,
           read_only=0),
        _f("BOM", "plm_bom", "PLM BOM", "Link", "plm_section", options="PLM BOM",
           search_index=1, **_COPIED),
        _f("BOM", "plm_revision_label", "PLM Revision", "Data", "plm_bom", **_COPIED),
        # ERPNext has no per-line scrap field; kept for reference, quantities are unchanged.
        _f("BOM Item", "plm_scrap_percent", "PLM Scrap %", "Percent", "qty", **_COPIED),
        _f("BOM Item", "plm_find_number", "PLM Find Number", "Data", "plm_scrap_percent", **_COPIED),
        _f("BOM Item", "plm_reference_designator", "PLM Reference Designator", "Small Text",
           "plm_find_number", **_COPIED),
        _f("BOM Item", "plm_is_phantom", "PLM Phantom", "Check", "plm_reference_designator", **_COPIED),
        _f("BOM Item", "plm_notes", "PLM Notes", "Small Text", "plm_is_phantom", **_COPIED),
        _f("BOM Item", "plm_bom_line_id", "PLM BOM Line ID", "Data", "plm_notes", **_COPIED),
    ]
