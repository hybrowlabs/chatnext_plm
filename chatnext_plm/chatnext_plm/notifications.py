# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

"""Approver notifications and assignments for PLM ECO (doc_events + scheduler)."""

import frappe
from frappe.utils import now_datetime

from chatnext_plm.logic import notify


def _users_by_role(roles):
	out = {}
	for role in {r for r in roles if r}:
		out[role] = frappe.get_all(
			"Has Role",
			filters={"role": role, "parenttype": "User"},
			pluck="parent",
		)
		out[role] = [
			u for u in out[role]
			if u not in ("Administrator", "Guest") and frappe.db.get_value("User", u, "enabled")
		]
	return out


def on_eco_update(doc, method=None):
	"""doc_events hook: assign pending approvers on entering In Approval and
	notify the requester on a final decision."""
	before = doc.get_doc_before_save()
	old = before.state if before else None
	if old == doc.state:
		return
	if old == "In Approval":
		from frappe.desk.form.assign_to import close_all_assignments

		# Open ToDos would also stop Frappe notifying the same approver on a resubmission.
		close_all_assignments(doc.doctype, doc.name, ignore_permissions=True)
	if doc.state == "In Approval":
		rows = [r.as_dict() for r in doc.approvals]
		users = notify.pending_approvers(rows, _users_by_role(r.get("approver_role") for r in rows))
		if users:
			from frappe.desk.form.assign_to import add

			add({
				"assign_to": users,
				"doctype": doc.doctype,
				"name": doc.name,
				"description": notify.approval_subject(doc.name, doc.title),
				"notify": 1,
			})
	elif doc.state in ("Approved", "Rejected", "Released") and doc.requested_by:
		frappe.sendmail(
			recipients=[doc.requested_by],
			subject=notify.decision_subject(doc.name, doc.state),
			message=notify.decision_subject(doc.name, doc.state),
			reference_doctype=doc.doctype,
			reference_name=doc.name,
			now=False,
		)


def remind_aging_approvals():
	"""Daily scheduler job: remind pending approvers of ECOs waiting too long."""
	days = frappe.db.get_single_value("PLM Settings", "approval_reminder_days")
	days = 3 if days is None else days
	if days <= 0:
		return
	rows = frappe.get_all("PLM ECO", filters={"state": "In Approval"}, fields=["name", "title", "state", "modified"])
	for r in notify.aging_approvals(rows, now_datetime(), days):
		eco = frappe.get_doc("PLM ECO", r["name"])
		approvals = [a.as_dict() for a in eco.approvals]
		users = notify.pending_approvers(approvals, _users_by_role(a.get("approver_role") for a in approvals))
		if users:
			frappe.sendmail(
				recipients=users,
				subject="Reminder: " + notify.approval_subject(eco.name, eco.title),
				message=notify.approval_subject(eco.name, eco.title),
				reference_doctype=eco.doctype,
				reference_name=eco.name,
			)


def remind_stale_checkouts():
	"""Daily scheduler job: remind users who hold a PLM Document check-out
	longer than PLM Settings > Stale Check-out After (days)."""
	days = frappe.db.get_single_value("PLM Settings", "stale_checkout_days")
	days = 7 if days is None else days
	if days <= 0:
		return
	rows = frappe.get_all(
		"PLM Document",
		filters={"checked_out_by": ["is", "set"]},
		fields=["name", "title", "checked_out_by", "checked_out_on"],
	)
	now = now_datetime()
	copy_managers = frappe.db.get_single_value("PLM Settings", "notify_manager_on_stale")
	managers = _users_by_role(["PLM Manager"]).get("PLM Manager", []) if copy_managers else []
	for r in notify.stale_checkouts(rows, now, days):
		age = int((now - r["checked_out_on"]).total_seconds() // 86400)
		subject = notify.stale_checkout_subject(r["name"], r["title"], r["checked_out_by"], age)
		frappe.sendmail(
			recipients=[r["checked_out_by"]],
			cc=[m for m in managers if m != r["checked_out_by"]],
			subject=subject,
			message=subject,
			reference_doctype="PLM Document",
			reference_name=r["name"],
		)
