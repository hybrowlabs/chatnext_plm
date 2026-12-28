# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

"""The approvals of a change order, and what they protect. The caller checks who may read the change."""

import frappe
from frappe import _

from chatnext_plm.logic import eco_logic

# The approvers of a change in these states are reading, or have read, what it will release.
AWAITING_RELEASE = (eco_logic.SUBMITTED, eco_logic.IN_APPROVAL, eco_logic.APPROVED)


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


def change_awaiting_release(target, name):
	"""The submitted or approved change that will release this record, with its state.

	``target`` is the field of an affected item that names it: ``item_revision_to`` or ``bom_to``.
	"""
	changes = frappe.get_all("PLM ECO Item", filters={target: name, "parenttype": "PLM ECO"}, pluck="parent")
	return changes and frappe.db.get_value(
		"PLM ECO", {"name": ["in", changes], "state": ["in", AWAITING_RELEASE]}, ["name", "state"], as_dict=True)


def refuse_edit(target, name):
	"""What was approved must be what is released."""
	change = change_awaiting_release(target, name)
	if not change:
		return
	if change["state"] == eco_logic.APPROVED:
		frappe.throw(_("{0} cannot be edited: change {1} is approved and releases it as it is. "
			"Ask a PLM Manager to cancel the change, then raise a new one.").format(name, change["name"]))
	frappe.throw(_("{0} cannot be edited while change {1} waits for approval. "
		"Ask an approver to reject the change, then reopen it.").format(name, change["name"]))


def refuse_alone(target, name, state):
	"""A release or cancellation of its own would pass the approvers by and leave the change stuck."""
	change = state in ("Released", "Cancelled") and change_awaiting_release(target, name)
	if change:
		frappe.throw(_("{0} is on change {1}, which is {2}, and is released with it. "
			"Reject or cancel the change first.").format(name, change["name"], _(change["state"])))
