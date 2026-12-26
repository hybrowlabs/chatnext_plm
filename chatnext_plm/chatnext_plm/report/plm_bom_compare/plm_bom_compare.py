# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

import frappe
from frappe import _

from chatnext_plm.api.guard import require_names
from chatnext_plm.chatnext_plm import bom_data
from chatnext_plm.logic import bom as bom_logic


def compare(bom_a, bom_b):
	require_names(bom_a, bom_b)
	for n in (bom_a, bom_b):
		frappe.get_doc("PLM BOM", n).check_permission("read")
	diff = bom_logic.diff_lines(bom_data.lines_of(bom_a), bom_data.lines_of(bom_b))
	rows = []
	for l in diff["added"]:
		rows.append({"component": l["component"], "change": "Added", "detail": "qty %s" % l.get("qty")})
	for l in diff["removed"]:
		rows.append({"component": l["component"], "change": "Removed", "detail": "qty %s" % l.get("qty")})
	for c in diff["changed"]:
		detail = "; ".join("%s: %s -> %s" % (f, d["from"], d["to"]) for f, d in c["changes"].items())
		rows.append({"component": c["component"], "change": "Changed", "detail": detail})
	return rows


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not (filters.bom_a and filters.bom_b):
		frappe.throw(_("Select two BOMs"))
	columns = [
		{"fieldname": "component", "label": _("Component"), "fieldtype": "Data", "width": 220},
		{"fieldname": "change", "label": _("Change"), "fieldtype": "Data", "width": 90},
		{"fieldname": "detail", "label": _("Detail"), "fieldtype": "Data", "width": 400},
	]
	return columns, compare(filters.bom_a, filters.bom_b)


@frappe.whitelist()
def compare_boms(bom_a, bom_b):
	return compare(bom_a, bom_b)
