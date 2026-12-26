# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

"""Frappe-facing ECO impact loader. Read-only against ERPNext; the maths is in
chatnext_plm.logic.impact."""

import json

import frappe
from frappe import _

from chatnext_plm import extensions
from chatnext_plm.api.guard import require_names
from chatnext_plm.chatnext_plm.buyers import open_subcontracting
from chatnext_plm.logic import impact as impact_logic


def _erp_item(revision):
	return frappe.db.get_value("PLM Item Revision", revision, "erpnext_item")


def _erp_bom(plm_bom):
	return frappe.db.get_value("PLM BOM", plm_bom, "erpnext_bom") if plm_bom else None


def _order_lines(doctype, done_field, states, codes):
	"""Lines for these items on the orders of one kind that are still open."""
	if not codes:
		return []
	lines = frappe.get_all(
		doctype + " Item",
		filters={"item_code": ["in", codes], "docstatus": 1},
		fields=["parent", "item_code", "qty", done_field, "conversion_factor"],
	)
	if not lines:
		return []
	parents = list({line.parent for line in lines})
	still_open = set(frappe.get_all(
		doctype, filters={"name": ["in", parents], "status": ["in", list(states)]}, pluck="name"))
	return [line for line in lines if line.parent in still_open]


def _subcontracted_lines(codes):
	"""The same for parts that subcontractors make. Their Purchase Order lines name the service as the item."""
	return [{"parent": order["name"], "item_code": order["item"], "qty": order["left"]}
		for order in open_subcontracting(codes)]


def _name_rows(rows):
	"""The item's name and unit as they were when the impact was recorded."""
	if not rows:
		return
	items = frappe.get_all(
		"Item", filters={"name": ["in", [r["item"] for r in rows]]}, fields=["name", "item_name", "stock_uom"])
	found = {item.name: item for item in items}
	for row in rows:
		item = found.get(row["item"])
		if item:
			row.update(title=item.item_name, uom=item.stock_uom)


def collect_impact(eco):
	"""Return the impact dict for an ECO document (no writes)."""
	rows = [r.as_dict() for r in eco.affected_items]
	codes = impact_logic.affected_item_codes(rows, _erp_item)
	boms = [b for r in rows for b in (_erp_bom(r.get("bom_from")), _erp_bom(r.get("bom_to"))) if b]

	work_orders = []
	if codes or boms:
		or_filters = {}
		if codes:
			or_filters["production_item"] = ["in", codes]
		if boms:
			or_filters["bom_no"] = ["in", boms]
		work_orders = frappe.get_all(
			"Work Order",
			or_filters=or_filters,
			filters={"status": ["in", list(impact_logic.OPEN_WORK_ORDER_STATES)], "docstatus": 1},
			fields=["name", "production_item", "bom_no", "status", "qty", "produced_qty"],
		)

	components = {}
	for code in codes:
		bom = frappe.db.get_value("BOM", {"item": code, "is_default": 1, "docstatus": 1}, "name")
		if bom:
			components[code] = frappe.get_all("BOM Item", filters={"parent": bom}, pluck="item_code")

	all_codes = list({*codes, *(c for v in components.values() for c in v)})
	bins = (
		frappe.get_all("Bin", filters={"item_code": ["in", all_codes]}, fields=["item_code", "warehouse", "actual_qty"])
		if all_codes
		else []
	)
	result = impact_logic.build_impact(
		codes, work_orders, bins, components, boms,
		_order_lines("Purchase Order", "received_qty", impact_logic.OPEN_PURCHASE_ORDER_STATES, all_codes)
		+ _subcontracted_lines(all_codes),
		_order_lines("Sales Order", "delivered_qty", impact_logic.OPEN_SALES_ORDER_STATES, all_codes),
	)
	_name_rows(result["rows"])
	result["item_count"] = len(rows)  # a new part has no ERPNext item code to count yet
	result["extensions"] = extensions.impact_sections(eco)
	return result


@frappe.whitelist(methods=["POST"])
def refresh_impact(name):
	"""Compute impact for an ECO and store the text in impact_summary."""
	require_names(name)
	eco = frappe.get_doc("PLM ECO", name)
	eco.check_permission("write")
	if eco.state in ("Released", "Cancelled"):
		frappe.throw(_("Impact cannot be refreshed for a closed ECO"))
	if eco.state not in ("Draft", "Submitted") and eco.impact_summary:
		frappe.throw(_("The impact was recorded when the ECO was submitted and cannot be changed"))
	result = collect_impact(eco)
	text = impact_logic.format_summary(result)
	eco.db_set({"impact_summary": text, "impact_json": json.dumps(result, default=str)}, update_modified=False)
	return {"summary": text, **result}
