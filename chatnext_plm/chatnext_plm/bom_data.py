# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

"""Load PLM BOM structures from the database for the framework-free logic."""

import frappe
from frappe import _

from chatnext_plm import extensions
from chatnext_plm import permissions_matrix as pm
from chatnext_plm.logic import bom as bom_logic
from chatnext_plm.logic import bom_types, open_work

ACTIVE_STATES = ("Draft", "In Review", "Released")


def structure_below(roots, states, extra=None, every_type=False):
	"""Return {item_revision: [line dicts]}, quantities per unit made, for ``roots`` and all they contain.

	Only BOMs in ``states`` count. ``extra`` is an optional {item_revision: lines} overlay (the
	document being validated), which replaces the stored BOM of the same revision. A revision is
	represented by its Manufacturing BOM for all plants if it has one; ``every_type`` takes the
	lines of all its BOMs, for cycle checks and release order.
	"""
	structure = dict(extra or {})
	seen, level = set(), set(roots)
	while level:
		seen |= level
		structure.update(_own_lines(level - set(structure), states, every_type))
		# A new line may still lack its component: Frappe checks mandatory fields after validate.
		level = {l["component"] for revision in level for l in structure.get(revision, ())
			if l["component"] and not bom_logic.is_item(l)} - seen
	return structure


def refused_items(lines):
	"""{Item code: why} for the ERPNext Items on these lines that ERPNext takes on no BOM."""
	codes = sorted({l.get("component") for l in lines if bom_logic.is_item(l) and l.get("component")})
	found = {}
	for field, reason in (("is_fixed_asset", _("a fixed asset")), ("disabled", _("disabled"))):
		for code in frappe.get_all("Item", filters={"name": ["in", codes], field: 1}, pluck="name") if codes else []:
			found[code] = reason
	return found


def _own_lines(revisions, states, every_type):
	"""The lines of these revisions' BOMs, one level only."""
	boms = revisions and frappe.get_all(
		"PLM BOM", filters={"item_revision": ["in", sorted(revisions)], "state": ["in", list(states)]},
		fields=["name", "item_revision", "bom_type", "plant", "quantity"])
	if not boms:
		return {}
	if not every_type:
		by_revision = {}
		for b in boms:
			by_revision.setdefault(b.item_revision, []).append(b)
		boms = [bom_types.preferred(found) for found in by_revision.values()]
	names = {b.name: b for b in boms}
	found = {b.item_revision: [] for b in boms}
	lines = frappe.get_all(
		"PLM BOM Line",
		filters={"parenttype": "PLM BOM", "parent": ["in", list(names)]},
		fields=["parent", "component", "component_type", "qty", "uom", "scrap_percent", "reference_designator", "is_phantom", "find_number"],
		order_by="parent, idx",
	)
	for l in lines:
		bom = names[l.parent]
		found[bom.item_revision] += bom_logic.per_unit([l], bom.get("quantity"))
	return found


def item_node(item):
	"""How ``structure_above`` names an ERPNext Item, to tell it from a revision of the same name."""
	return ("Item", item)


def structure_above(target, states, item=False):
	"""Return {item_revision: [{component, component_type}]} for every BOM in ``states`` that
	contains ``target``, directly or not. Lines that do not lead to it are left out.

	``target`` is a revision, or with ``item`` an ERPNext Item, which is then ``item_node(target)``
	in the result.
	"""
	structure, seen, level = {}, set() if item else {target}, {target}
	while level:
		lines = frappe.get_all(
			"PLM BOM Line",
			filters={"parenttype": "PLM BOM", "component": ["in", sorted(level)]},
			fields=["parent", "component", "component_type"])
		lines = [l for l in lines if bom_logic.is_item(l) == item]
		names = sorted({l.parent for l in lines})
		revisions = {b.name: b.item_revision for b in names and frappe.get_all(
			"PLM BOM", filters={"name": ["in", names], "state": ["in", list(states)]},
			fields=["name", "item_revision"])}
		for l in lines:
			if l.parent in revisions:
				structure.setdefault(revisions[l.parent], []).append(
					{"component": item_node(l.component) if item else l.component,
						"component_type": l.component_type})
		level = set(revisions.values()) - seen
		seen |= level
		item = False  # above the first level there are only revisions
	return structure


def readable(states):
	"""``states`` narrowed to the BOM states the current user may see."""
	# System Manager carries the PLM Manager rows, as in pm.can().
	roles = [pm.MANAGER if r == pm.SYSTEM_MANAGER else r for r in frappe.get_roles()]
	visible = pm.visible_states(roles, pm.BOM)
	return states if visible is None else tuple(s for s in states if s in visible)


def explode(bom, limit, qty=1):
	"""The levels of a loaded PLM BOM that fit in ``limit`` rows, through the BOMs the current user
	may see, and a note that says where the list stops, if it does.
	"""
	structure = structure_below([bom.item_revision], readable(ACTIVE_STATES), extra={
		bom.item_revision: bom_logic.per_unit([l.as_dict() for l in bom.lines], bom.quantity)})
	try:
		levels = bom_logic.levels_within(structure, bom.item_revision, limit)
		rows = bom_logic.explode(structure, bom.item_revision, float(qty), levels=levels)
	except ValueError as e:  # a loop, or more levels than explode follows
		frappe.throw(str(e))
	note = levels and frappe._("This list stops at level {0}. All levels together are more than {1} rows.").format(
		levels, limit)
	return rows, note or ""


def has_sub_boms(lines):
	"""Whether a component on these lines has a BOM that explode would follow."""
	revisions = [l.get("component") for l in lines if l.get("component_type") != "Item"]
	return bool(revisions and frappe.get_all(
		"PLM BOM", filters={"item_revision": ["in", revisions], "state": ["in", list(readable(ACTIVE_STATES))]},
		pluck="name", limit=1))


def retire_replaced_boms(item_revision):
	"""Obsolete the Released BOMs of the part's Obsolete revisions once a newer one has its BOM
	of the same type and
	plant.

	Until then the old BOM stays, so a part is never left without one.
	"""
	part = frappe.db.get_value("PLM Item Revision", item_revision, "part_number")
	states = {r.name: r.state for r in frappe.get_all(
		"PLM Item Revision", filters={"part_number": part}, fields=["name", "state"])}
	boms = frappe.get_all(
		"PLM BOM", filters={"item_revision": ["in", list(states)], "state": "Released"},
		fields=["name", "item_revision", "bom_type", "plant"])
	current = {bom_types.key(b) for b in boms if states[b.item_revision] == "Released"}
	for b in boms:
		if states[b.item_revision] == "Obsolete" and bom_types.key(b) in current:
			frappe.db.set_value("PLM BOM", b.name, "state", "Obsolete")
			extensions.state_written("PLM BOM", b.name, "Released", "Obsolete")


def cancel_open_boms(item_revision):
	"""Cancel the unreleased BOMs of a Cancelled revision: they can never be released, and would
	still be listed where their components are used.
	"""
	for bom in frappe.get_all("PLM BOM", fields=["name", "state"],
			filters={"item_revision": item_revision, "state": ["in", ["Draft", "In Review"]]}):
		frappe.db.set_value("PLM BOM", bom.name, "state", "Cancelled")
		extensions.state_written("PLM BOM", bom.name, bom.state, "Cancelled")


def lines_of(bom_name):
	"""Lines of one BOM, quantities per unit made."""
	rows = frappe.get_all(
		"PLM BOM Line",
		filters={"parenttype": "PLM BOM", "parent": bom_name},
		fields=["component", "qty", *bom_logic.COMPARED_FIELDS],
		order_by="idx",
	)
	quantity = frappe.db.get_value("PLM BOM", bom_name, "quantity")
	return bom_logic.per_unit([dict(r) for r in rows], quantity)


def lines_by_bom(names):
	"""{BOM name: what ``lines_of`` returns}, with two queries for any number of BOMs."""
	lines = {name: [] for name in names}
	if not lines:
		return lines
	quantities = {b["name"]: b["quantity"] for b in frappe.get_all(
		"PLM BOM", filters={"name": ["in", list(lines)]}, fields=["name", "quantity"])}
	for row in frappe.get_all(
		"PLM BOM Line",
		filters={"parenttype": "PLM BOM", "parent": ["in", list(lines)]},
		fields=["parent", "component", "qty", *bom_logic.COMPARED_FIELDS],
		order_by="parent, idx",
	):
		line = dict(row)
		lines[line.pop("parent")].append(line)
	return {name: bom_logic.per_unit(found, quantities.get(name)) for name, found in lines.items()}


def component_titles(lines):
	"""{component: name} for BOM lines the caller may read. An Item is found by its label
	too, because a revision may have the same name."""
	revisions = [l.get("component") for l in lines if l.get("component_type") != "Item"]
	items = [l.get("component") for l in lines if l.get("component_type") == "Item"]
	titles = {r["name"]: r["title"] for r in frappe.get_list(
		"PLM Item Revision", filters={"name": ["in", revisions or [""]]},
		fields=["name", "title"])}
	# get_all: PLM roles have no Item permission. Only the name is read, and only for
	# codes on a BOM this user may read, which already shows the code.
	for r in frappe.get_all(
		"Item", filters={"name": ["in", items or [""]]}, fields=["name", "item_name"]):
		names = [r["name"]] if r["name"] not in revisions else []
		for name in [*names, bom_logic.label({"component": r["name"], "component_type": "Item"})]:
			titles[name] = r["item_name"]
	return titles


def part_numbers(components):
	"""{revision: part number} for the components that are revisions the caller may read."""
	return {r["name"]: r["part_number"] for r in frappe.get_list(
		"PLM Item Revision", filters={"name": ["in", components or [""]]},
		fields=["name", "part_number"])}


def superseded(names):
	"""Which of these PLM BOMs a Work Order should no longer use."""
	boms = names and frappe.get_all("PLM BOM", filters={"name": ["in", names]},
		fields=["name", "state", "item_revision"])
	if not boms:
		return set()
	parts = frappe.get_all("PLM Item Revision",
		filters={"name": ["in", [b.get("item_revision") for b in boms]]}, pluck="part_number")
	revisions = frappe.get_all("PLM Item Revision", filters={"part_number": ["in", parts]},
		fields=["name", "part_number", "state"])
	return open_work.superseded_boms(boms, revisions)


def plan_lines(plans, **filters):
	"""The lines of these Production Plans that still make something from a BOM."""
	if not plans:
		return []
	filters = dict(filters, parent=["in", plans], parenttype="Production Plan")
	return open_work.lines_to_order(
		frappe.get_all("Production Plan Item", filters=filters,
			fields=["parent", "item_code", "bom_no", "planned_qty", "ordered_qty"]),
		frappe.get_all("Production Plan Sub Assembly Item", filters=filters,
			fields=["parent", "production_item", "bom_no", "qty", "ordered_qty", "type_of_manufacturing"]))
