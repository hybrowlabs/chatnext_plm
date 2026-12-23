# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

import frappe
from frappe import _

from chatnext_plm.logic import open_work


def execute(filters=None):
	frappe.has_permission("Work Order", "read", throw=True)
	frappe.has_permission("PLM BOM", "read", throw=True)
	wos = frappe.get_list(
		"Work Order",
		filters={"status": ["in", list(open_work.OPEN_WORK_ORDER_STATUSES)], "bom_no": ["is", "set"]},
		fields=["name", "production_item", "bom_no", "status", "qty"],
	)
	bom_names = sorted({w["bom_no"] for w in wos})
	erp_to_plm, states = {}, {}
	if bom_names:
		for r in frappe.get_all("BOM", filters={"name": ["in", bom_names], "plm_bom": ["is", "set"]},
								fields=["name", "plm_bom"]):
			erp_to_plm[r["name"]] = r["plm_bom"]
		for r in frappe.get_all("PLM BOM", filters={"name": ["in", list(erp_to_plm.values())]},
								fields=["name", "state"]):
			states[r["name"]] = r["state"]
	data = open_work.superseded_work_orders(wos, erp_to_plm, states)
	columns = [
		{"fieldname": "work_order", "label": _("Work Order"), "fieldtype": "Link", "options": "Work Order", "width": 150},
		{"fieldname": "production_item", "label": _("Item"), "fieldtype": "Link", "options": "Item", "width": 150},
		{"fieldname": "bom_no", "label": _("ERPNext BOM"), "fieldtype": "Link", "options": "BOM", "width": 150},
		{"fieldname": "plm_bom", "label": _("PLM BOM (Obsolete)"), "fieldtype": "Link", "options": "PLM BOM", "width": 150},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 100},
		{"fieldname": "qty", "label": _("Qty"), "fieldtype": "Float", "width": 80},
	]
	return columns, data
