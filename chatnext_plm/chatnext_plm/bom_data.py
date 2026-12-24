# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

"""Load PLM BOM structures from the database for the framework-free logic."""

import frappe

from chatnext_plm import extensions
from chatnext_plm import permissions_matrix as pm
from chatnext_plm.logic import bom as bom_logic
from chatnext_plm.logic import bom_types

ACTIVE_STATES = ("Draft", "In Review", "Released")


def load_structure(states=("Released",), extra=None, every_type=False):
	"""Return {item_revision: [line dicts]} for BOMs in ``states``, quantities per unit made.

	``extra`` is an optional {item_revision: lines} overlay (the document being
	validated), which replaces the stored BOM of the same revision. A revision is
	represented by its Manufacturing BOM if it has one; ``every_type`` takes the
	lines of all its BOMs, for cycle checks and release order.
	"""
	boms = frappe.get_all(
		"PLM BOM", filters={"state": ["in", list(states)]},
		fields=["name", "item_revision", "bom_type", "quantity"])
	if not every_type:
		by_revision = {}
		for b in boms:
			by_revision.setdefault(b.item_revision, []).append(b)
		boms = [bom_types.preferred(found) for found in by_revision.values()]
	names = {b.name: b for b in boms}
	structure = {b.item_revision: [] for b in boms}
	if names:
		lines = frappe.get_all(
			"PLM BOM Line",
			filters={"parenttype": "PLM BOM", "parent": ["in", list(names)]},
			fields=["parent", "component", "component_type", "qty", "uom", "scrap_percent", "reference_designator", "is_phantom", "find_number"],
			order_by="parent, idx",
		)
		for l in lines:
			bom = names[l.parent]
			structure[bom.item_revision] += bom_logic.per_unit([l], bom.get("quantity"))
	if extra:
		structure.update(extra)
	return structure


def readable(states):
	"""``states`` narrowed to the BOM states the current user may see."""
	# System Manager carries the PLM Manager rows, as in pm.can().
	roles = [pm.MANAGER if r == pm.SYSTEM_MANAGER else r for r in frappe.get_roles()]
	visible = pm.visible_states(roles, pm.BOM)
	return states if visible is None else tuple(s for s in states if s in visible)


def retire_replaced_boms(item_revision):
	"""Obsolete the Released BOMs of the part's Obsolete revisions once a newer one has its BOM
	of the same type.

	Until then the old BOM stays, so a part is never left without one.
	"""
	part = frappe.db.get_value("PLM Item Revision", item_revision, "part_number")
	states = {r.name: r.state for r in frappe.get_all(
		"PLM Item Revision", filters={"part_number": part}, fields=["name", "state"])}
	boms = frappe.get_all(
		"PLM BOM", filters={"item_revision": ["in", list(states)], "state": "Released"},
		fields=["name", "item_revision", "bom_type"])
	current = {bom_types.kind(b.bom_type) for b in boms if states[b.item_revision] == "Released"}
	for b in boms:
		if states[b.item_revision] == "Obsolete" and bom_types.kind(b.bom_type) in current:
			frappe.db.set_value("PLM BOM", b.name, "state", "Obsolete")
			extensions.state_changed("PLM BOM", b.name, "Released", "Obsolete")


def lines_of(bom_name):
	"""Lines of one BOM, quantities per unit made."""
	rows = frappe.get_all(
		"PLM BOM Line",
		filters={"parenttype": "PLM BOM", "parent": bom_name},
		fields=["component", "qty", "uom", "scrap_percent", "reference_designator", "is_phantom", "find_number"],
		order_by="idx",
	)
	quantity = frappe.db.get_value("PLM BOM", bom_name, "quantity")
	# rounded so that float division does not show as a difference between two BOMs
	return [dict(line, qty=round(line["qty"], 9)) for line in bom_logic.per_unit([dict(r) for r in rows], quantity)]
