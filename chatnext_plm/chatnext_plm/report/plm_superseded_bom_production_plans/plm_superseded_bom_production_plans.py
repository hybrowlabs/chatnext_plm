# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

import frappe
from frappe import _

from chatnext_plm.chatnext_plm import bom_data
from chatnext_plm.logic import open_work


def execute(filters=None):
	frappe.has_permission("Production Plan", "read", throw=True)
	frappe.has_permission("PLM BOM", "read", throw=True)
	plans = frappe.get_list("Production Plan", fields=["name", "status"], filters={
		"status": ["in", list(open_work.OPEN_PLAN_STATUSES)]})
	lines = bom_data.plan_lines([plan["name"] for plan in plans])
	erp_to_plm = {bom["name"]: bom["plm_bom"] for bom in lines and frappe.get_all(
		"BOM", filters={"name": ["in", sorted({line["bom_no"] for line in lines})], "plm_bom": ["is", "set"]},
		fields=["name", "plm_bom"])}
	data = open_work.superseded_plan_lines(
		lines, {plan["name"]: plan["status"] for plan in plans}, erp_to_plm,
		bom_data.superseded(list(erp_to_plm.values())))
	columns = [
		{"fieldname": "production_plan", "label": _("Production Plan"), "fieldtype": "Link", "options": "Production Plan", "width": 170},
		{"fieldname": "production_item", "label": _("Item"), "fieldtype": "Link", "options": "Item", "width": 150},
		{"fieldname": "bom_no", "label": _("ERPNext BOM"), "fieldtype": "Link", "options": "BOM", "width": 150},
		{"fieldname": "plm_bom", "label": _("PLM BOM (Superseded)"), "fieldtype": "Link", "options": "PLM BOM", "width": 150},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 120},
		{"fieldname": "qty", "label": _("Qty to Order"), "fieldtype": "Float", "width": 100},
	]
	return columns, data
