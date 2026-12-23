# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

"""Load PLM BOM structures from the database for the framework-free logic."""

import frappe

ACTIVE_STATES = ("Draft", "In Review", "Released")


def load_structure(states=("Released",), extra=None):
	"""Return {item_revision: [line dicts]} for BOMs in ``states``.

	``extra`` is an optional {item_revision: lines} overlay (the document being
	validated), which replaces the stored BOM of the same revision.
	"""
	boms = frappe.get_all("PLM BOM", filters={"state": ["in", list(states)]}, fields=["name", "item_revision"])
	names = {b.name: b.item_revision for b in boms}
	structure = {rev: [] for rev in names.values()}
	if names:
		lines = frappe.get_all(
			"PLM BOM Line",
			filters={"parenttype": "PLM BOM", "parent": ["in", list(names)]},
			fields=["parent", "component", "component_type", "qty", "uom", "scrap_percent", "reference_designator", "is_phantom"],
			order_by="parent, idx",
		)
		for l in lines:
			structure[names[l.parent]].append(dict(l))
	if extra:
		structure.update(extra)
	return structure


def lines_of(bom_name):
	rows = frappe.get_all(
		"PLM BOM Line",
		filters={"parenttype": "PLM BOM", "parent": bom_name},
		fields=["component", "qty", "uom", "scrap_percent", "reference_designator", "is_phantom"],
		order_by="idx",
	)
	return [dict(r) for r in rows]
