# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

import frappe
from frappe import _
from frappe.utils import now_datetime

from chatnext_plm.logic import open_work


def execute(filters=None):
	frappe.has_permission("PLM ECO", "read", throw=True)
	ecos = frappe.get_list(
		"PLM ECO",
		filters={"state": ["in", list(open_work.OPEN_ECO_STATES)]},
		fields=["name", "title", "state", "priority", "requested_by", "submitted_on", "modified"],
	)
	data = open_work.open_eco_rows(ecos, now_datetime())
	columns = [
		{"fieldname": "eco", "label": _("ECO"), "fieldtype": "Link", "options": "PLM ECO", "width": 140},
		{"fieldname": "title", "label": _("Title"), "fieldtype": "Data", "width": 240},
		{"fieldname": "state", "label": _("State"), "fieldtype": "Data", "width": 110},
		{"fieldname": "priority", "label": _("Priority"), "fieldtype": "Data", "width": 90},
		{"fieldname": "requested_by", "label": _("Requested By"), "fieldtype": "Link", "options": "User", "width": 160},
		{"fieldname": "age_days", "label": _("Days Since Update"), "fieldtype": "Int", "width": 110},
	]
	return columns, data
