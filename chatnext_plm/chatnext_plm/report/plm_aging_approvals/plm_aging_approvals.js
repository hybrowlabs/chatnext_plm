// Copyright (c) 2026, Hybrowlabs and contributors
// License: AGPL-3.0-or-later. See LICENSE.
frappe.query_reports["PLM Aging Approvals"] = {
	filters: [
		{ fieldname: "min_days", label: __("Waiting at least (days)"), fieldtype: "Int" },
	],
};
