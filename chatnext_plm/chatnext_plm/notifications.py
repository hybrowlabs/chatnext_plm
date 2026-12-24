# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

"""Approver notifications and assignments for PLM ECO (doc_events + scheduler)."""

from html import escape

import frappe
from frappe.utils import now_datetime

from chatnext_plm.logic import notify
from chatnext_plm.logic.open_work import OPEN_WORK_ORDER_STATUSES


def _send(**message):
	"""Mail is a courtesy: a site that cannot send it must not block the work."""
	try:
		frappe.sendmail(**message)
	except Exception:
		# Drop the queued "set up an Email Account" popup; the action itself succeeded.
		frappe.clear_last_message()
		frappe.log_error(title="PLM notification failed: %s" % message.get("reference_name"))


def tell_holder(document, title, holder):
	"""Say that someone else ended this user's check-out of a PLM Document."""
	if not holder or holder == frappe.session.user:
		return
	subject = notify.check_out_ended_subject(document, title, frappe.session.user)
	_send(recipients=[holder], subject=subject, message=subject,
		reference_doctype="PLM Document", reference_name=document)


def users_by_role(roles):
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


def _approvers(doc):
	"""Users with a decision to make on this document; none outside In Approval."""
	if not doc or doc.state != "In Approval":
		return []
	rows = [r.as_dict() for r in doc.approvals]
	return notify.pending_approvers(rows, users_by_role(r.get("approver_role") for r in rows))


def _sync_assignments(doc, before):
	"""Open and close approval ToDos as the set of pending approvers changes."""
	had, wanted = _approvers(before), _approvers(doc)
	gone = [u for u in had if u not in wanted]
	new = [u for u in wanted if u not in had]
	if not gone and not new:
		return
	from frappe.desk.form import assign_to

	if gone:
		# The description prefix keeps assignments people made by hand open.
		for todo in frappe.get_all(
			"ToDo",
			filters={
				"reference_type": doc.doctype,
				"reference_name": doc.name,
				"status": "Open",
				"allocated_to": ["in", gone],
				"description": ["like", notify.APPROVAL_PREFIX + "%"],
			},
			fields=["name", "allocated_to"],
		):
			assign_to.set_status(
				doc.doctype, doc.name, todo=todo.name, assign_to=todo.allocated_to,
				status="Closed", ignore_permissions=True,
			)
	if new:
		assign_to.add({
			"assign_to": new,
			"doctype": doc.doctype,
			"name": doc.name,
			"description": notify.approval_subject(doc.name, doc.title),
			"notify": 1,
		})


def on_eco_update(doc, method=None):
	"""doc_events hook: keep approver assignments current and notify the
	requester on a final decision."""
	before = doc.get_doc_before_save()
	_sync_assignments(doc, before)
	if (before.state if before else None) == doc.state:
		return
	if doc.state in ("Approved", "Rejected", "Released") and doc.requested_by:
		_send(
			recipients=[doc.requested_by],
			subject=notify.decision_subject(doc.name, doc.state),
			message=notify.decision_message(
				doc.name, doc.state, [r.as_dict() for r in doc.approvals],
				frappe.utils.get_url_to_form(doc.doctype, doc.name),
			),
			reference_doctype=doc.doctype,
			reference_name=doc.name,
			now=False,
		)


def on_share_update(doc, method=None):
	"""doc_events hook: tell a supplier about a part newly shared with them.

	The share's notes are for internal use and are not sent.
	"""
	before = doc.get_doc_before_save()
	if before and (before.user, before.item_revision) == (doc.user, doc.item_revision):
		return
	part = frappe.db.get_value("PLM Item Revision", doc.item_revision,
			["part_number", "revision", "title", "state"], as_dict=True)
	# The supplier page shows Released revisions only.
	if not part or part.state != "Released" or not frappe.db.get_value("User", doc.user, "enabled"):
		return
	subject = "%s revision %s has been shared with you" % (part.part_number, part.revision)
	_send(
		recipients=[doc.user],
		subject=subject,
		message='%s<br>%s<br><a href="%s">Open your shared parts</a>' % (
			escape(subject), escape(part.title or ""), escape(frappe.utils.get_url("/plm/supplier"))),
		reference_doctype=doc.doctype,
		reference_name=doc.name,
		now=False,
	)


def tell_planners(eco):
	"""chatnext_plm_on_eco_release hook: name the open Work Orders still on a replaced BOM."""
	old = [r.bom_from for r in eco.affected_items if r.bom_from and r.bom_from != r.bom_to]
	old = old and frappe.get_all("PLM BOM", filters={"name": ["in", old], "state": "Obsolete"}, pluck="name")
	erp = old and frappe.get_all("BOM", filters={"plm_bom": ["in", old]}, pluck="name")
	orders = erp and frappe.get_all("Work Order", filters={
			"bom_no": ["in", erp], "status": ["in", list(OPEN_WORK_ORDER_STATUSES)]}, pluck="name")
	planners = orders and users_by_role(["PLM Planner"])["PLM Planner"]
	if not planners:
		return
	subject = "%s: %d open Work Orders use a superseded BOM" % (eco.name, len(orders))
	_send(
		recipients=planners,
		subject=subject,
		message='%s<br>%s<br><a href="%s">Open the report</a>' % (
			escape(subject), escape(", ".join(sorted(orders))),
			escape(frappe.utils.get_url_to_report("PLM Superseded BOM Work Orders"))),
		reference_doctype="PLM ECO",
		reference_name=eco.name,
		now=False,
	)


def remind_aging_approvals():
	"""Daily scheduler job: remind pending approvers of ECOs waiting too long."""
	days = frappe.db.get_single_value("PLM Settings", "approval_reminder_days")
	days = 3 if days is None else days
	if days <= 0:
		return
	rows = frappe.get_all("PLM ECO", filters={"state": "In Approval"}, fields=["name", "title", "state", "submitted_on", "modified"])
	for r in notify.aging_approvals(rows, now_datetime(), days):
		eco = frappe.get_doc("PLM ECO", r["name"])
		approvals = [a.as_dict() for a in eco.approvals]
		users = notify.pending_approvers(approvals, users_by_role(a.get("approver_role") for a in approvals))
		if users:
			_send(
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
	managers = users_by_role(["PLM Manager"]).get("PLM Manager", []) if copy_managers else []
	for r in notify.stale_checkouts(rows, now, days):
		age = int((now - r["checked_out_on"]).total_seconds() // 86400)
		subject = notify.stale_checkout_subject(r["name"], r["title"], r["checked_out_by"], age)
		_send(
			recipients=[r["checked_out_by"]],
			cc=[m for m in managers if m != r["checked_out_by"]],
			subject=subject,
			message=subject,
			reference_doctype="PLM Document",
			reference_name=r["name"],
		)
