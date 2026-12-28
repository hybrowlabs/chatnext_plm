# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Writes the BOM of a part from the SolidWorks assembly it stands for."""

import frappe

from chatnext_plm.cad.integration import part_access
from chatnext_plm.cad.integration.part_properties import part_of
from chatnext_plm.cad.logic import bom as rules
from chatnext_plm.cad.logic.problem import Problem, _
from chatnext_plm.cad.refusal import refuse, translated
from chatnext_plm.chatnext_plm.doctype.plm_bom.plm_bom import copy_to
from chatnext_plm.logic import bom_types

BOM, REVISION, ITEM = "PLM BOM", "PLM Item Revision", "Item"


def update(cad, entry, cads):
    """Return (name of the BOM or None, warnings)."""
    part = part_of(cad, entry["item_revision"])
    if not entry["update_bom"] or cad.cad_type != "Assembly" or not part:
        return None, []
    uses = [_use(child, cads[child["cad_file"]]) for child in entry["children"]
            if child["kind"] == "Component" and not child["excluded"]]
    bom = _bom_of(part)
    kind, detail = _barrier(part, bom)
    if kind == part_access.HIDDEN:
        return None, [translated(Problem(
            _("The BOM of {0} is not updated or compared, because you may not see it."), cad.file_name))]
    kept, added, warnings = rules.merge(bom.lines, uses, bom.quantity or 1)
    if not rules.differs(bom.lines, kept, added):
        return (None if bom.is_new() else bom.name), [translated(warning) for warning in warnings]
    problem = _problem(cad, bom, kind, detail, kept or added)
    if problem:
        return (None if bom.is_new() else bom.name), [translated(problem)]
    for position, values in kept.items():
        bom.lines[position].update(values)
    bom.set("lines", [bom.lines[position] for position in kept])
    for line in added:
        bom.append("lines", line)
    bom.save()
    return bom.name, [translated(warning) for warning in warnings]


def create_manufacturing(item_revision):
    """Copy the Engineering BOM into a Draft Manufacturing BOM. A repeat returns the first one."""
    revision = frappe.get_doc(REVISION, item_revision, for_update=True)
    revision.check_permission("read")
    source, target = (_stored(revision.name, kind) for kind in ("Engineering", "Manufacturing"))
    if target:
        frappe.get_doc(BOM, target).check_permission("read")
        return target
    if not source:
        refuse([Problem(_("{0} has no Engineering BOM yet. Check in its assembly first."), revision.name)],
               frappe._("Cannot create the Manufacturing BOM"))
    return copy_to(revision, source, "Manufacturing")


def _bom_of(part):
    kind = frappe.get_single("PLM CAD Settings").bom_type or "Engineering"
    name = _stored(part, kind)
    if name:
        return frappe.get_doc(BOM, name, for_update=True)
    bom = frappe.new_doc(BOM)
    bom.item_revision, bom.bom_type, bom.quantity = part, kind, 1
    return bom


def _stored(part, kind):
    """The BOM of this type for all plants. Its name can be from before types were in the name."""
    boms = frappe.get_all(BOM, filters={"item_revision": part}, fields=["name", "bom_type", "plant"])
    return next((bom.name for bom in boms if bom_types.key(bom) == (kind, "")), None)


def _barrier(part, bom):
    """As `part_access.barrier`. A BOM that is still to be made has only its part and the right to make it."""
    if not frappe.has_permission(REVISION, "read", frappe.get_doc(REVISION, part)):
        return part_access.HIDDEN, None
    if not bom.is_new():
        return part_access.barrier(bom) or (None, None)
    return (None, None) if frappe.has_permission(BOM, "create", bom) else (part_access.READ_ONLY, None)


def _problem(cad, bom, kind, detail, lines):
    if kind == part_access.STATE:
        return Problem(_("{0} is not updated, because it is {1}. It differs from {2}."),
                       bom.name, detail, cad.file_name)
    if kind == part_access.READ_ONLY:
        return Problem(_("The BOM of {0} is not updated, because you may not change it."), cad.file_name)
    if kind == part_access.CHANGE:
        return Problem(_("{0} is not updated, because change {1} waits to release it as it is. "
                         "It differs from {2}."), bom.name, detail, cad.file_name)
    if not lines:
        # Deleting the BOM could lose what a person typed into its lines, and PLM refuses an empty one.
        return Problem(_("{0} has no components for the BOM any more. {1} still has its old lines. Change or "
                         "delete it."), cad.file_name, bom.name)
    return None


def _use(child, cad):
    """The check-in has refused a configuration that PLM does not know."""
    row = next(row for row in cad.configurations if row.configuration.lower() == child["configuration"].lower())
    return {"cad_file": cad.name, "configuration": row.configuration, "qty": child["qty"],
            "component_type": ITEM if cad.is_library else REVISION,
            "component": row.item if cad.is_library else row.item_revision}
