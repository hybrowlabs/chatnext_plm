# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""ERPNext BOMs that still use the replaced BOM of a sub-assembly.

An ERPNext BOM keeps the sub-assembly BOM that was the default when it was made, and its exploded
list with it. ERPNext's own "Replace BOM" log moves such lines and rebuilds the lists and costs.
"""

import frappe
from frappe import _

from chatnext_plm.logic.bom_types import key, takes_default

SAVEPOINT = "plm_replace_bom"


def replaced_in_use(erp_bom):
    """Older PLM-made BOMs of the same Item, type and plant that a submitted BOM still uses."""
    current = frappe.db.get_value("BOM", erp_bom, ["item", "plm_bom", "is_default"], as_dict=True)
    if not current or not current.is_default:
        return []  # ERPNext only gives a line the default BOM
    return _in_use(current.item, _key(current.plm_bom), erp_bom)


def older(erp_bom):
    """The PLM-made BOMs of the same Item, type and plant that were made before this one."""
    current = frappe.db.get_value("BOM", erp_bom, ["item", "plm_bom", "creation"], as_dict=True)
    return _made_for(current.item, _key(current.plm_bom), {"creation": ["<", current.creation]}) if current else []


def still_used(item, bom):
    """The same for a PLM BOM that has no ERPNext BOM yet, the latest one first."""
    return _in_use(item, key(bom)) if takes_default(bom) else []


def _in_use(item, wanted, new_bom=None):
    others = _made_for(item, wanted, {"name": ["!=", new_bom or ""]})
    if not others:
        return []
    used = frappe.get_all(
        "BOM Item", filters={"bom_no": ["in", others], "docstatus": 1, "parenttype": "BOM"}, pluck="bom_no")
    return [name for name in others if name in used]


def _made_for(item, wanted, filters):
    """The submitted PLM-made BOMs of this Item, type and plant, the latest one first."""
    boms = frappe.get_all("BOM", fields=["name", "plm_bom"], order_by="creation desc", filters=dict(
        filters, item=item, docstatus=1, plm_bom=["is", "set"]))
    return [bom.name for bom in boms if _key(bom.plm_bom) == wanted]


def names_on(erp_bom):
    """What names this ERPNext BOM and is active: ERPNext does not let such a BOM be deactivated."""
    parents = {name for doctype in ("BOM Item", "BOM Operation") for name in frappe.get_all(
        doctype, filters={"bom_no": erp_bom, "docstatus": 1, "parenttype": "BOM"}, pluck="parent")}
    boms = frappe.get_all("BOM", filters={"name": ["in", sorted(parents)], "docstatus": 1, "is_active": 1},
                          pluck="name") if parents else []
    return sorted(boms), sorted(frappe.get_all(
        "Subcontracting BOM", filters={"finished_good_bom": erp_bom, "is_active": 1}, pluck="name"))


def with_component(item_code):
    """The active BOMs that list this Item. The BOM of a disabled Item does not count: nobody can make it."""
    parents = frappe.get_all("BOM Item", filters={
        "item_code": item_code, "docstatus": 1, "parenttype": "BOM"}, pluck="parent")
    boms = frappe.get_all("BOM", filters={"name": ["in", sorted(set(parents))], "docstatus": 1, "is_active": 1},
                          fields=["name", "item"]) if parents else []
    made = frappe.get_all("Item", filters={"name": ["in", sorted({bom.item for bom in boms})], "disabled": 0},
                          pluck="name") if boms else []
    return sorted(bom.name for bom in boms if bom.item in made)


def _key(plm_bom):
    return key(frappe.db.get_value("PLM BOM", plm_bom, ["bom_type", "plant"], as_dict=True) or {})


def replace(erp_bom):
    """Queue ERPNext's replacement for each of them. Returns why ERPNext refused, if it did."""
    errors = []
    for old in replaced_in_use(erp_bom):
        frappe.db.savepoint(SAVEPOINT)
        try:
            log = frappe.get_doc({"doctype": "BOM Update Log", "update_type": "Replace BOM",
                                  "current_bom": old, "new_bom": erp_bom})
            log.insert(ignore_permissions=True)
            log.submit()
        except frappe.ValidationError as error:
            frappe.db.rollback(save_point=SAVEPOINT)  # gate: ok - rolls back to the savepoint only
            errors.append(_("Other BOMs still use the replaced BOM {0}: {1}").format(
                old, frappe.utils.strip_html(str(error))))
    return errors
