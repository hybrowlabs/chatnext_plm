// Copyright (c) 2026, Hybrowlabs and contributors
// License: GNU Affero General Public License v3.0 or later. See LICENSE.
frappe.query_reports["PLM ECO History"] = {
	filters: [
		{ fieldname: "state", label: __("State"), fieldtype: "Select", options: "\nDraft\nSubmitted\nIn Approval\nApproved\nReleased\nRejected\nCancelled" },
		{ fieldname: "eco_type", label: __("ECO Type"), fieldtype: "Link", options: "PLM ECO Type" },
		{ fieldname: "requested_by", label: __("Requested By"), fieldtype: "Link", options: "User" },
		{ fieldname: "decision", label: __("Decision"), fieldtype: "Select", options: "\nPending\nApproved\nRejected" },
		{ fieldname: "from_date", label: __("From"), fieldtype: "Date" },
		{ fieldname: "to_date", label: __("To"), fieldtype: "Date" },
	],
};
