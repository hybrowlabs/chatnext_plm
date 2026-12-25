# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

import frappe
from frappe import _

from chatnext_plm.chatnext_plm import bom_data
from chatnext_plm.logic import bom as bom_logic

#: A widely shared part can have millions of paths to the top.
MAX_ROWS = 5000


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if bool(filters.component) == bool(filters.item):
		frappe.throw(_("Select either a component or an ERPNext Item"))
	frappe.has_permission("PLM BOM", "read", throw=True)
	states = ("Released",) if filters.get("released_only") else bom_data.ACTIVE_STATES
	target = filters.component or filters.item
	structure = bom_data.structure_above(target, bom_data.readable(states))
	if filters.item:
		# A line naming a part revision of the same name is not this Item.
		structure = {parent: [l for l in lines if l["component"] != target or l.get("component_type") == "Item"]
			for parent, lines in structure.items()}
	rows = bom_logic.where_used(structure, target, bool(filters.get("multi_level")), limit=MAX_ROWS + 1)
	message = None
	if len(rows) > MAX_ROWS:
		rows = rows[:MAX_ROWS]
		message = _("Only the first {0} rows are shown, the nearest levels first.").format(MAX_ROWS)
	parts = {p["name"]: p for p in frappe.get_list(
		"PLM Item Revision", filters={"name": ["in", [r["parent"] for r in rows] or [""]]},
		fields=["name", "title", "state"], limit_page_length=0)}
	data = [{"parent": r["parent"], "title": parts.get(r["parent"], {}).get("title"),
		"state": parts.get(r["parent"], {}).get("state"), "level": r["level"],
		"path": " > ".join(r["path"])} for r in rows]
	columns = [
		{"fieldname": "parent", "label": _("Used In"), "fieldtype": "Link", "options": "PLM Item Revision", "width": 200},
		{"fieldname": "title", "label": _("Title"), "fieldtype": "Data", "width": 220},
		{"fieldname": "state", "label": _("State"), "fieldtype": "Data", "width": 90},
		{"fieldname": "level", "label": _("Level"), "fieldtype": "Int", "width": 70},
		{"fieldname": "path", "label": _("Path"), "fieldtype": "Data", "width": 400},
	]
	return columns, data, message
