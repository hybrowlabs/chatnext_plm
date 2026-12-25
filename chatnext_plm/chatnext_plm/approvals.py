# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

"""Load the approvals of a change order. The caller checks who may read the change."""

import frappe


def of_change(eco):
	"""The approvals asked for on a change, with each approver's full name."""
	rows = frappe.get_all(
		"PLM ECO Approval", filters={"parent": eco, "parenttype": "PLM ECO"},
		fields=["name", "approver_role", "user", "decision", "comment", "decided_on", "stage", "practice"], order_by="idx")
	users = [r["user"] for r in rows if r.get("user")]
	names = {u["name"]: u["full_name"] for u in frappe.get_all(
		"User", filters={"name": ["in", users]}, fields=["name", "full_name"])} if users else {}
	for row in rows:
		row["user_name"] = names.get(row.get("user")) or row.get("user")
	return rows
