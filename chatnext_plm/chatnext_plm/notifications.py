# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

"""Approver notifications and assignments for PLM ECO (doc_events + scheduler)."""

from datetime import timedelta
from html import escape

import frappe
from frappe import _
from frappe.utils import now_datetime

from chatnext_plm.chatnext_plm import practice
from chatnext_plm.chatnext_plm.approvals import change_awaiting_release
from chatnext_plm.logic import eco_logic, notify
from chatnext_plm.logic.open_work import OPEN_PLAN_STATUSES, OPEN_WORK_ORDER_STATUSES

#: Who the workflow lets approve or reject a change request.
REQUEST_DECIDERS = ("PLM Manager", "PLM Quality Manager")


def _send(about=None, **message):
	"""Mail a message and list it on the Notifications page.

	Both are a courtesy: a site that cannot send must not block the work.
	about is the DocType of a message that names several records.
	Frappe also mails disabled accounts, so those are taken out here.
	"""
	people = [*message["recipients"], *message.get("cc", [])]
	gone = frappe.get_all("User", filters={"name": ["in", people or [""]], "enabled": 0}, pluck="name")
	for field in ("recipients", "cc"):
		if field in message:
			message[field] = [u for u in message[field] if u not in gone]
	if not message["recipients"]:
		return
	_list(message, about)
	try:
		frappe.sendmail(**message)
	except Exception:
		# Drop the queued "set up an Email Account" popup; the action itself succeeded.
		frappe.clear_last_message()
		frappe.log_error(title="PLM notification failed: %s" % message.get("reference_name"))


def _list(message, about):
	from frappe.desk.doctype.notification_log.notification_log import enqueue_create_notification

	try:
		enqueue_create_notification([*message["recipients"], *message.get("cc", [])], {
			"type": "Alert",  # Frappe sends no mail of its own for this type
			"subject": escape(message["subject"]),
			"document_type": message.get("reference_doctype") or about,
			"document_name": message.get("reference_name"),
			"from_user": frappe.session.user,
		})
	except Exception:
		frappe.log_error(title="PLM notification failed: %s" % message.get("reference_name"))


def linked(text, doctype, name):
	"""A mail body: the text, then a link to the record."""
	return '%s<br><a href="%s">%s</a>' % (
		escape(text), escape(frappe.utils.get_url_to_form(doctype, name)), escape(name))


def _person(user):
	"""How a message names a user: by full name, or by login where there is none."""
	return frappe.db.get_value("User", user, "full_name") or user


def user_or_managers(user):
	"""Who to ask to act: this user, or the PLM Managers when no person reads that account."""
	if not user or user in ("Administrator", "Guest") or frappe.db.get_value("User", user, "enabled") == 0:
		return users_by_role(["PLM Manager"])["PLM Manager"]
	return [user]


def _owner_or_managers(doctype, record):
	"""The owner of a record that needs work, or the PLM Managers when the owner cannot open it."""
	owner = record["owner"]
	recipients = user_or_managers(owner)
	if recipients == [owner] and not frappe.has_permission(doctype, "read", doc=record["name"], user=owner):
		return users_by_role(["PLM Manager"])["PLM Manager"]
	return recipients


def tell_holder(document, title, holder):
	"""Say that someone else ended this user's check-out of a PLM Document."""
	if not holder or holder == frappe.session.user:
		return
	subject = notify.check_out_ended_subject(document, title, _person(frappe.session.user))
	_send(recipients=[holder], subject=subject, message=linked(subject, "PLM Document", document),
		reference_doctype="PLM Document", reference_name=document)


def _replaced_documents(document):
	"""The documents that this one replaces, directly or through others."""
	found, current = [], document
	while current := frappe.db.get_value("PLM Document", current, "supersedes"):
		if current in (document, *found):
			break
		found.append(current)
	return found


def tell_document_replaced(document):
	"""A document that replaces others was released: tell the owners of the parts that still link an earlier one.

	A part is left out when one of its revisions already links the new document.
	"""
	def users_of(documents):
		linking = frappe.get_all("PLM Document Link", pluck="parent",
			filters={"parenttype": "PLM Item Revision", "document": ["in", documents or [""]]})
		return frappe.get_all("PLM Item Revision", order_by="name", fields=["name", "part_number", "title", "state", "owner"],
			filters={"name": ["in", linking or [""]], "state": ["in", ["Draft", "In Review", "Released"]]})

	done = {r["part_number"] for r in users_of([document])}
	mails = {}
	for revision in users_of(_replaced_documents(document)):
		if revision["part_number"] in done:
			continue
		text = "%s (%s)" % (revision["title"], revision["state"])
		for user in _owner_or_managers("PLM Item Revision", revision):
			mails.setdefault(user, []).append(linked(text, "PLM Item Revision", revision["name"]))
	for user, lines in mails.items():
		_send(
			recipients=[user],
			subject=notify.document_replaced_subject(document, len(lines)),
			message="%s<br>%s<br>%s" % (
				linked("The new document:", "PLM Document", document), "<br>".join(lines),
				"A new revision of a released part links the new document by itself. In a draft, link it yourself."),
			reference_doctype="PLM Document",
			reference_name=document,
		)


def tell_sharer(share, supplier):
	"""Tell whoever shared a part that the supplier has confirmed it."""
	row = frappe.db.get_value("PLM Supplier Share", share, ["owner", "item_revision"], as_dict=True)
	if row.owner in (supplier, "Administrator") or not frappe.db.get_value("User", row.owner, "enabled"):
		return
	part = frappe.db.get_value("PLM Item Revision", row.item_revision,
			["part_number", "revision"], as_dict=True)
	subject = "%s confirmed %s revision %s" % (_person(supplier), part.part_number, part.revision)
	_send(
		recipients=[row.owner],
		subject=subject,
		message='%s<br><a href="%s">Open the share</a>' % (
			escape(subject), escape(frappe.utils.get_url_to_form("PLM Supplier Share", share))),
		reference_doctype="PLM Supplier Share",
		reference_name=share,
		now=False,
	)


def users_by_role(roles):
	"""{role: its enabled users}."""
	out = {role: [] for role in roles if role}
	holders = frappe.get_all(
		"Has Role",
		filters={"role": ["in", list(out) or [""]], "parenttype": "User"},
		fields=["role", "parent"],
	)
	enabled = set(frappe.get_all(
		"User", filters={"name": ["in", [h["parent"] for h in holders] or [""]], "enabled": 1},
		pluck="name")) - {"Administrator", "Guest"}
	for holder in holders:
		if holder["parent"] in enabled:
			out[holder["role"]].append(holder["parent"])
	return out


def active_suppliers():
	"""Enabled users with the supplier role: the only ones a part can still be shared with."""
	return set(users_by_role(["PLM Supplier"])["PLM Supplier"])


def _who_can_decide(doc):
	"""Users to ask about the pending rows. Authors cannot approve their own ECO, and
	without a decider role nobody is offered Approve or Reject."""
	rows = [r.as_dict() for r in doc.approvals]
	holders = users_by_role([*(r.get("approver_role") for r in rows), *eco_logic.DECIDER_ROLES])
	deciders = {u for role in eco_logic.DECIDER_ROLES for u in holders.get(role, [])}
	return [u for u in notify.pending_approvers(rows, holders)
		if u in deciders and practice.may_decide(u, doc.name, doc.get("owner"), doc.get("requested_by"))]


def _approvers(doc):
	"""Users with a decision to make on this document; none outside In Approval."""
	if not doc or doc.state != "In Approval":
		return []
	return _who_can_decide(doc)


def _open_todos(eco, prefix):
	"""Open assignments this module made. The prefix leaves out those made by hand."""
	return frappe.get_all(
		"ToDo",
		filters={
			"reference_type": "PLM ECO",
			"reference_name": eco,
			"status": "Open",
			"description": ["like", prefix + "%"],
		},
		fields=["name", "allocated_to"],
	)


def _close(eco, todos):
	if not todos:
		return
	from frappe.desk.form import assign_to

	for todo in todos:
		assign_to.set_status(
			"PLM ECO", eco, todo=todo.name, assign_to=todo.allocated_to,
			status="Closed", ignore_permissions=True,
		)


def _planners(eco):
	"""The planners who can decide on the stock of this change."""
	return [u for u in users_by_role(["PLM Planner"])["PLM Planner"]
		if frappe.has_permission("PLM ECO", "read", doc=eco, user=u)]


def planners_asked(eco):
	"""Whether somebody who can still answer has been asked for a stock decision not yet made."""
	asked = {t.allocated_to for t in _open_todos(eco, notify.STOCK_PREFIX)}
	return bool(asked) and not asked.isdisjoint(_planners(eco))


def ask_planners(eco):
	"""Assign a change to every planner who may read it; returns how many there are."""
	planners = _planners(eco)
	if planners:
		from frappe.desk.form import assign_to

		assign_to.add({
			"assign_to": planners,
			"doctype": "PLM ECO",
			"name": eco,
			"description": notify.stock_question(eco),
			"notify": 1,
		})
	return len(planners)


def close_stock_question(eco):
	"""The stock decisions are made, or no longer needed."""
	_close(eco, _open_todos(eco, notify.STOCK_PREFIX))


def _sync_assignments(doc, before):
	"""Open and close approval ToDos as the set of pending approvers changes."""
	had, wanted = _approvers(before), _approvers(doc)
	left = bool(before) and before.state == "In Approval" and doc.state != "In Approval"
	new = [u for u in wanted if u not in had]
	if not left and not new and all(u in wanted for u in had):
		return
	# Every approval assignment of someone no longer asked, also one whose holder has
	# since lost a role.
	_close(doc.name, [t for t in _open_todos(doc.name, notify.APPROVAL_PREFIX) if t.allocated_to not in wanted])
	if new:
		from frappe.desk.form import assign_to

		assign_to.add({
			"assign_to": new,
			"doctype": doc.doctype,
			"name": doc.name,
			"description": notify.approval_subject(doc.name, doc.title),
			"notify": 1,
		})


def _ask_for_release(doc):
	"""Release is a manager's action; without this an approved change just sits."""
	if frappe.db.get_value("PLM ECO Type", doc.eco_type, "auto_release"):
		return
	managers = [u for u in users_by_role(["PLM Manager"])["PLM Manager"] if u != frappe.session.user]
	if not managers:
		return
	subject = "%s is approved and waiting to be released" % doc.name
	_send(
		recipients=managers,
		subject=subject,
		message='%s<br>%s<br><a href="%s">%s</a>' % (
			escape(subject), escape(doc.title or ""),
			escape(frappe.utils.get_url_to_form(doc.doctype, doc.name)), escape(doc.name)),
		reference_doctype=doc.doctype,
		reference_name=doc.name,
		now=False,
	)


def on_eco_update(doc, method=None):
	"""doc_events hook: keep approver assignments current and notify the
	requester on a final decision."""
	before = doc.get_doc_before_save()
	_sync_assignments(doc, before)
	_tell_task_holders(doc, before)
	if before and before.state == "Approved" and (
			doc.state != "Approved" or not eco_logic.stock_undecided(doc.get("affected_items"))):
		close_stock_question(doc.name)
	if (before.state if before else None) == doc.state:
		return
	if doc.state == "Approved":
		_ask_for_release(doc)
	if doc.state == "Released" and doc.get("source_ecr"):
		_tell_request_author(doc)
	# Whoever cancels their own change knows it already.
	cancelled = doc.state == "Cancelled" and doc.requested_by != frappe.session.user
	if (cancelled or doc.state in ("Approved", "Rejected", "Released")) and doc.requested_by:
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


def _tell_request_author(eco):
	"""Tell the person who raised the change request that the change order for it is released."""
	request = frappe.db.get_value("PLM ECR", eco.source_ecr, ["name", "title", "owner"], as_dict=True)
	# The requester of the change order gets the mail about the release anyway.
	if not request or request.owner in (frappe.session.user, eco.requested_by, "Administrator"):
		return
	subject = notify.request_released_subject(request.name, request.title, eco.name)
	_send(recipients=[request.owner], subject=subject, message=linked(subject, "PLM ECR", request.name),
		reference_doctype="PLM ECR", reference_name=request.name)


def _can_open_changes(user):
	return bool(frappe.db.get_value("User", user, "enabled") and frappe.has_permission("PLM ECO", "read", user=user))


def _tell_task_holders(doc, before):
	"""Tell people about the open tasks this save gives them.

	Not a ToDo: Frappe keeps one for each person and record, so a task could hide an approval request.
	"""
	unreachable = []
	for user, subjects in notify.new_tasks(doc, before).items():
		if user in (frappe.session.user, "Administrator"):
			continue
		if not _can_open_changes(user):
			unreachable.append(_person(user))
			continue
		_send(
			recipients=[user],
			subject=notify.tasks_subject(doc.name, doc.title, len(subjects)),
			message="<br>".join([*map(escape, subjects), linked("", doc.doctype, doc.name)]),
			reference_doctype=doc.doctype,
			reference_name=doc.name,
		)
	if unreachable:
		frappe.msgprint(_("Not told about their task, because they cannot open change orders: {0}").format(
			escape(", ".join(unreachable))), alert=True)


def on_review_update(doc, method=None):
	"""doc_events hook: only managers can release, so tell them what was submitted."""
	before = doc.get_doc_before_save()
	if doc.state != "In Review" or (before and before.state == doc.state):
		return
	by = frappe.session.user
	managers = [u for u in users_by_role(["PLM Manager"]).get("PLM Manager", []) if u != by]
	if not managers:
		return
	subject = notify.review_subject(doc.name, _person(by))
	_send(
		recipients=managers,
		subject=subject,
		message='%s<br><a href="%s">%s</a>' % (
			escape(subject), escape(frappe.utils.get_url_to_form(doc.doctype, doc.name)), escape(doc.name)),
		reference_doctype=doc.doctype,
		reference_name=doc.name,
		now=False,
	)


def _request_deciders():
	return {user for users in users_by_role(REQUEST_DECIDERS).values() for user in users}


def on_ecr_update(doc, method=None):
	"""doc_events hook: tell the deciders about a new request, and its author the answer."""
	before = doc.get_doc_before_save()
	if not before or before.state == doc.state:
		return
	by = frappe.session.user
	if doc.state == "Submitted":
		recipients = sorted(_request_deciders() - {by})
		subject = notify.review_subject(doc.name, _person(by))
	elif doc.state in ("Approved", "Rejected", "Cancelled"):
		author = doc.owner
		told = author not in (by, "Administrator") and frappe.db.get_value("User", author, "enabled")
		recipients = [author] if told else []
		subject = notify.decision_subject(doc.name, doc.state)
	else:
		if before.state == "Submitted":
			_tell_owner_of_return(doc, before)
		return
	if not recipients:
		return
	message = linked(subject, doc.doctype, doc.name)
	reason = frappe.flags.get("plm_ecr_reason")
	if doc.state == "Rejected" and reason:
		message += "<br>" + escape(reason).replace("\n", "<br>")
	_send(recipients=recipients, subject=subject, message=message,
		reference_doctype=doc.doctype, reference_name=doc.name)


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


def _offered(document):
	"""Whether suppliers who have a part with this document can download it."""
	return bool(document and document.state == "Released" and document.external_visible
		and (document.file or "").startswith(("/files/", "/private/files/")))


def on_document_update(doc, method=None):
	"""doc_events hook: a document released or made obsolete, or shown to suppliers."""
	before = doc.get_doc_before_save()
	if before and before.state != doc.state:
		if doc.state == "Released":
			_tell_owner(doc, "has been released")
		elif doc.state == "Obsolete":
			_tell_owner(doc, "was made obsolete")
	if _offered(doc) and not _offered(before):
		_tell_suppliers_of_file(doc)


def _tell_suppliers_of_file(doc):
	"""Tell suppliers that a part they already have got a file.

	One message for each supplier: the parts differ, and nobody learns who else has them.
	"""
	linked_to = frappe.get_all("PLM Document Link", filters={
			"document": doc.name, "parenttype": "PLM Item Revision"}, pluck="parent")
	parts = {r.name: r for r in frappe.get_all("PLM Item Revision", filters={
			"name": ["in", linked_to or [""]], "state": "Released"}, fields=["name", "part_number", "revision"])}
	shares = frappe.get_all("PLM Supplier Share", filters={"item_revision": ["in", list(parts) or [""]]},
			fields=["name", "user", "item_revision"], order_by="item_revision")
	for user in sorted({s.user for s in shares} & (active_suppliers() if shares else set())):
		mine = [s for s in shares if s.user == user]
		names = ["%s revision %s" % (parts[s.item_revision].part_number, parts[s.item_revision].revision) for s in mine]
		subject = notify.file_ready_subject(doc.title or doc.name, names)
		_send(
			recipients=[user],
			subject=subject,
			message='%s<br>%s<br><a href="%s">Open your shared parts</a>' % (
				escape(subject), "<br>".join(map(escape, names)), escape(frappe.utils.get_url("/plm/supplier"))),
			reference_doctype="PLM Supplier Share",
			reference_name=mine[0].name,
		)


def tell_planners(eco):
	"""chatnext_plm_on_eco_release hook."""
	rows = eco.affected_items
	_tell_planners(eco, [r.bom_from for r in rows if r.bom_from and r.bom_from != r.bom_to],
		[r.item_revision_from for r in rows if r.item_revision_from])


def _tell_planners(doc, boms, revisions):
	"""Name the open Work Orders and Production Plans on the BOMs that doc replaced.

	boms: PLM BOMs; revisions: replaced revisions, whose BOMs all count.
	"""
	# Imported here: bom_data loads the extension hooks, which load this module.
	from chatnext_plm.chatnext_plm import bom_data

	# A replaced revision can have more BOMs than the one a change order names, for example a plant's.
	if revisions:
		boms = boms + frappe.get_all("PLM BOM", filters={"item_revision": ["in", revisions]}, pluck="name")
	found = _open_orders(bom_data.superseded(boms))
	reports = {"open Work Orders": "PLM Superseded BOM Work Orders",
	           "open Production Plans": "PLM Superseded BOM Production Plans"}
	_mail_planners(doc, found, "use a superseded BOM", lambda what: '<br><a href="%s">Open the report %s</a>' % (
		escape(frappe.utils.get_url_to_report(reports[what])), escape(reports[what])))


def _tell_planners_of_retired_part(doc):
	"""Nothing replaced this part, so its BOMs are not superseded and the reports do not list the orders."""
	boms = frappe.get_all("PLM BOM", filters={"item_revision": doc.name}, pluck="name")
	_mail_planners(doc, _open_orders(boms), "make an obsolete part")


def _tell_assembly_owners(doc):
	"""Nothing replaced this part, so the owners of the BOMs that use it must take it out or choose another."""
	live = ["in", ["Draft", "In Review", "Released"]]
	revisions = frappe.get_all("PLM Item Revision", filters={"part_number": doc.part_number}, pluck="name")
	using = frappe.get_all("PLM BOM Line", pluck="parent", filters={
		"parenttype": "PLM BOM", "component_type": "PLM Item Revision", "component": ["in", revisions]})
	boms = frappe.get_all("PLM BOM", order_by="name", fields=["name", "item_revision", "state", "owner"],
		filters={"name": ["in", using or [""]], "state": live})
	assemblies = {r["name"]: r["title"] for r in frappe.get_all("PLM Item Revision", fields=["name", "title"],
		filters={"name": ["in", [b["item_revision"] for b in boms] or [""]], "state": live})}
	mails = {}
	for bom in boms:
		if bom["item_revision"] not in assemblies:
			continue
		text = "%s (%s)" % (assemblies[bom["item_revision"]], bom["state"])
		for user in _owner_or_managers("PLM BOM", bom):
			if user != frappe.session.user:
				mails.setdefault(user, []).append(linked(text, "PLM BOM", bom["name"]))
	for user, lines in mails.items():
		_send(
			recipients=[user],
			subject=notify.obsolete_component_subject(doc.name, len(lines)),
			message="%s<br>%s<br>%s" % (
				linked("The obsolete part:", doc.doctype, doc.name), "<br>".join(lines),
				"No released revision replaces the part. Take it out of a draft BOM. For a released BOM, make a new revision of the assembly."),
			reference_doctype=doc.doctype,
			reference_name=doc.name,
		)


def _open_orders(boms):
	"""{what: names} of the open Work Orders and Production Plans on these PLM BOMs."""
	erp = boms and frappe.get_all("BOM", filters={"plm_bom": ["in", sorted(boms)]}, pluck="name")
	orders = erp and frappe.get_all("Work Order", filters={
			"bom_no": ["in", erp], "status": ["in", list(OPEN_WORK_ORDER_STATUSES)]}, pluck="name")
	found = {"open Work Orders": orders, "open Production Plans": _open_plans(erp)}
	return {what: names for what, names in found.items() if names}


def _mail_planners(doc, found, problem, link=lambda what: ""):
	planners = found and users_by_role(["PLM Planner"])["PLM Planner"]
	if not planners:
		return
	subject = "%s: %s %s" % (
		doc.name, " and ".join("%d %s" % (len(names), what) for what, names in found.items()), problem)
	_send(
		recipients=planners,
		subject=subject,
		message="<br>".join([escape(subject)] + [
			escape(", ".join(sorted(names))) + link(what) for what, names in found.items()]),
		reference_doctype=doc.doctype,
		reference_name=doc.name,
		now=False,
	)


def _open_plans(erp_boms):
	"""Production Plans that still have quantity to order from one of these ERPNext BOMs."""
	from chatnext_plm.chatnext_plm import bom_data

	if not erp_boms:
		return []
	plans = frappe.get_all("Production Plan", filters={"status": ["in", list(OPEN_PLAN_STATUSES)]}, pluck="name")
	return sorted({line["production_plan"] for line in bom_data.plan_lines(plans, bom_no=["in", erp_boms])})


def tell_reshare(revision):
	"""Ask Document Controllers, or else the managers, to share a released revision with holders of an earlier one."""
	rev = frappe.db.get_value("PLM Item Revision", revision, ["part_number", "revision", "state"], as_dict=True)
	if not rev or rev.state != "Released":
		return
	names = frappe.get_all("PLM Item Revision", filters={"part_number": rev.part_number}, pluck="name")
	shares = frappe.get_all("PLM Supplier Share", filters={"item_revision": ["in", names]},
			fields=["user", "item_revision"])
	missing = {s.user for s in shares} - {s.user for s in shares if s.item_revision == revision}
	missing &= active_suppliers()
	if not missing:
		return
	holders = users_by_role(["PLM Document Controller", "PLM Manager"])
	subject = "%s revision %s is released: %d supplier%s an earlier revision" % (
		rev.part_number, rev.revision, len(missing), " holds" if len(missing) == 1 else "s hold")
	_send(
		recipients=holders["PLM Document Controller"] or holders["PLM Manager"],
		subject=subject,
		message='%s<br><a href="%s">Open the report</a>' % (
			escape(subject), escape(frappe.utils.get_url_to_report("PLM Outdated Supplier Shares"))),
		reference_doctype="PLM Item Revision",
		reference_name=revision,
		now=False,
	)


def _tell_retired_part(doc):
	"""Ask Document Controllers to tell the suppliers who were given a part that has no Released revision any more."""
	names = frappe.get_all("PLM Item Revision", filters={"part_number": doc.part_number}, pluck="name")
	given = set(frappe.get_all("PLM Supplier Share", filters={"item_revision": ["in", names]}, pluck="user"))
	suppliers = sorted(_person(user) for user in given & active_suppliers())
	if not suppliers:
		return
	holders = users_by_role(["PLM Document Controller", "PLM Manager"])
	_send(
		recipients=holders["PLM Document Controller"] or holders["PLM Manager"],
		subject=notify.retired_part_subject(doc.name, len(suppliers)),
		message="They no longer see it in the app, but may still have its files. Please tell them:<br>%s<br>%s" % (
			"<br>".join(map(escape, suppliers)), linked("", doc.doctype, doc.name)),
		reference_doctype=doc.doctype,
		reference_name=doc.name,
	)


def on_bom_update(doc, method=None):
	"""doc_events hook: a BOM released from its form. An ECO release tells its requester instead."""
	before = doc.get_doc_before_save()
	_tell_owner_of_return(doc, before)
	if doc.state == "Obsolete" and before and before.state == "Released":
		_tell_planners(doc, [doc.name], [])
	if doc.state == "Released" and before and before.state != "Released":
		if not frappe.flags.get("plm_eco_release"):
			_tell_owner(doc, "has been released")


def production_settings_left_out(bom, message):
	"""The sync made an ERPNext BOM without some settings of the one before."""
	bom.add_comment("Comment", escape(message))
	_send(recipients=user_or_managers(bom.get("owner")),
		subject="%s: production settings left out in ERPNext" % bom.name,
		message=linked(message, bom.doctype, bom.name),
		reference_doctype=bom.doctype, reference_name=bom.name)


def on_revision_update(doc, method=None):
	"""doc_events hook: a revision released or made obsolete from its form.

	A release writes the state of the replaced revision without saving it, so that does not come here.
	"""
	before = doc.get_doc_before_save()
	_tell_owner_of_return(doc, before)
	if doc.state == "Obsolete" and before and before.state == "Released":
		_tell_retired_part(doc)
		_tell_planners_of_retired_part(doc)
		_tell_assembly_owners(doc)
	if doc.state == "Released" and not (before and before.state == "Released"):
		tell_reshare(doc.name)
		# A record inserted as Released was adopted or imported, not released just now.
		if before:
			_tell_owner(doc, "has been released")
			if doc.get("previous_revision"):
				_tell_planners(doc, [], [doc.previous_revision])


def _tell_owner_of_return(doc, before):
	"""Without this, the owner waits for a review that has ended."""
	if not before or before.state == doc.state:
		return
	if doc.state == "Draft":
		_tell_owner(doc, "was returned to Draft")
	elif doc.state == "Cancelled":
		_tell_owner(doc, "was cancelled")


def _tell_owner(doc, what):
	"""Tell the person who made the record what somebody else did with it."""
	by = frappe.session.user
	owner = doc.get("owner")
	if owner in (None, by, "Administrator") or not frappe.db.get_value("User", owner, "enabled"):
		return
	subject = "%s %s by %s" % (doc.name, what, _person(by))
	_send(recipients=[owner], subject=subject, message=linked(subject, doc.doctype, doc.name),
		reference_doctype=doc.doctype, reference_name=doc.name)


def tell_reshare_after_eco(eco):
	"""chatnext_plm_on_eco_release hook: the ECO writes states without saving each revision."""
	for revision in sorted({r.item_revision_to for r in eco.affected_items if r.item_revision_to}):
		tell_reshare(revision)


def _reminder_days():
	days = frappe.db.get_single_value("PLM Settings", "approval_reminder_days")
	return 3 if days is None else days


def remind_aging_approvals():
	"""Daily scheduler job: remind pending approvers of ECOs waiting too long,
	or the PLM Managers when nobody can decide."""
	days = _reminder_days()
	if days <= 0:
		return
	rows = frappe.get_all("PLM ECO", filters={"state": "In Approval", "is_sample": 0}, fields=["name", "title", "state", "submitted_on", "modified"])
	approvals = {}
	for a in frappe.get_all(
		"PLM ECO Approval",
		filters={"parent": ["in", [r["name"] for r in rows] or [""]], "parenttype": "PLM ECO"},
		fields=["parent", "approver_role", "decision", "stage", "decided_on"]):
		approvals.setdefault(a["parent"], []).append(a)
	for r in rows:
		r["asked_on"] = eco_logic.asked_on(r, approvals.get(r["name"], []))
	for r in notify.aging_approvals(rows, now_datetime(), days):
		eco = frappe.get_doc("PLM ECO", r["name"])
		users = _who_can_decide(eco)
		if users:
			text = notify.approval_subject(eco.name, eco.title)
			subject = "Reminder: " + text
		else:
			users = users_by_role(["PLM Manager"])["PLM Manager"]
			subject = notify.undecidable_subject(eco.name, eco.title)
			text = subject + ". Give it to another person, or give someone the approver role."
		_send(
			recipients=users,
			subject=subject,
			message=linked(text, eco.doctype, eco.name),
			reference_doctype=eco.doctype,
			reference_name=eco.name,
		)


def remind_waiting_requests():
	"""Daily scheduler job: remind the people who can decide a change request that waits too long,
	or the PLM Managers when only its author could. Nobody decides their own request.
	The PLM Managers also hear of an approved request that no change order answers."""
	days = _reminder_days()
	if days <= 0:
		return
	_remind_unanswered_requests(days)
	# A submitted request cannot be edited, so its last change is the submission.
	waiting = frappe.get_all("PLM ECR", filters={
		"state": "Submitted", "modified": ["<", now_datetime() - timedelta(days=days)]},
		fields=["name", "title", "owner"], order_by="modified")
	deciders = _request_deciders() if waiting else set()
	for request in waiting:
		users = sorted(deciders - {request["owner"]})
		text = subject = notify.request_waits_subject(request["name"], request["title"])
		if not users:
			users = users_by_role(["PLM Manager"])["PLM Manager"]
			subject = notify.undecidable_request_subject(request["name"], request["title"])
			text = subject + ". Its author cannot decide it. Give another person the PLM Manager role."
		_send(recipients=users, subject=subject, message=linked(text, "PLM ECR", request["name"]),
			reference_doctype="PLM ECR", reference_name=request["name"])


def _remind_unanswered_requests(days):
	"""An approved request cannot be edited, so its last change is the approval or the loss of its change order."""
	unanswered = frappe.get_all("PLM ECR", filters={
		"state": "Approved", "linked_eco": ["is", "not set"],
		"modified": ["<", now_datetime() - timedelta(days=days)]},
		fields=["name", "title"], order_by="modified")
	managers = users_by_role(["PLM Manager"])["PLM Manager"] if unanswered else []
	for request in unanswered:
		subject = notify.unanswered_request_subject(request["name"], request["title"])
		_send(recipients=managers, subject=subject, message=linked(subject, "PLM ECR", request["name"]),
			reference_doctype="PLM ECR", reference_name=request["name"])


def remind_stock_questions():
	"""Daily scheduler job: one mail to each planner about the stock decisions asked for too long ago.
	The PLM Managers get those that no planner can answer."""
	days = _reminder_days()
	if days <= 0:
		return
	asked = set(frappe.get_all("ToDo", filters={
		"reference_type": "PLM ECO", "status": "Open", "description": ["like", notify.STOCK_PREFIX + "%"],
		"creation": ["<", now_datetime() - timedelta(days=days)]}, pluck="reference_name"))
	if not asked:
		return
	managers, lines = users_by_role(["PLM Manager"])["PLM Manager"], {}
	for eco in frappe.get_all("PLM ECO", filters={"name": ["in", sorted(asked)], "state": "Approved"},
			fields=["name", "title"], order_by="name"):
		planners = _planners(eco["name"])
		text = "%s - %s" % (eco["name"], eco["title"])
		if not planners:
			text += ". No planner can answer. Give a person the PLM Planner role and ask again."
		# The desk form of an approved change is locked for a planner, so link to the page for the task.
		page = frappe.utils.get_url("/plm/%s/%s" % ("impact" if planners else "release", eco["name"]))
		line = '<a href="%s">%s</a>' % (escape(page), escape(text))
		for user in planners or managers:
			lines.setdefault(user, []).append(line)
	for user, waiting in lines.items():
		_send(
			about="PLM ECO",
			recipients=[user],
			subject=notify.stock_questions_subject(len(waiting)),
			message="<br>".join(waiting),
		)


def _waiting_reviews(days):
	"""Parts and BOMs in review for longer than this, unless a change will release them."""
	waiting = []
	for doctype, about, target in (
			("PLM Item Revision", "title", "item_revision_to"), ("PLM BOM", "item_revision", "bom_to")):
		# A record in review cannot be edited, so its last change is the submission.
		rows = frappe.get_all(doctype, filters={
			"state": "In Review", "modified": ["<", now_datetime() - timedelta(days=days)]},
			fields=["name", "owner", about], order_by="modified")
		waiting += [dict(r, doctype=doctype, about=r[about]) for r in rows
			if not change_awaiting_release(target, r["name"])]
	return waiting


def remind_waiting_reviews():
	"""Daily scheduler job: one mail to each PLM Manager about the parts and BOMs they can release.
	Nobody releases a part they created, so that is only mentioned when no other manager can."""
	days = _reminder_days()
	waiting = _waiting_reviews(days) if days > 0 else []
	managers = users_by_role(["PLM Manager"])["PLM Manager"] if waiting else []
	for manager in managers:
		lines = []
		for r in waiting:
			text = "%s - %s" % (r["name"], r["about"])
			if r["doctype"] == "PLM Item Revision" and r["owner"] == manager:
				if len(managers) > 1:
					continue
				text += ". You created this part. Give another person the PLM Manager role to release it."
			lines.append(linked(text, r["doctype"], r["name"]))
		if lines:
			_send(
				about="PLM Item Revision",
				recipients=[manager],
				subject=notify.waiting_reviews_subject(len(lines)),
				message="<br>".join(lines),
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
		filters={"checked_out_by": ["is", "set"], "is_sample": 0},
		fields=["name", "title", "checked_out_by", "checked_out_on"],
	)
	now = now_datetime()
	copy_managers = frappe.db.get_single_value("PLM Settings", "notify_manager_on_stale")
	managers = users_by_role(["PLM Manager"]).get("PLM Manager", []) if copy_managers else []
	for r in notify.stale_checkouts(rows, now, days):
		recipients = user_or_managers(r["checked_out_by"])
		age = int((now - r["checked_out_on"]).total_seconds() // 86400)
		subject = notify.stale_checkout_subject(r["name"], r["title"], _person(r["checked_out_by"]), age)
		_send(
			recipients=recipients,
			cc=[m for m in managers if m not in recipients],
			subject=subject,
			message=linked(subject, "PLM Document", r["name"]),
			reference_doctype="PLM Document",
			reference_name=r["name"],
		)


def remind_documents_to_release():
	"""Daily scheduler job: tell Document Controllers which drafts were checked in the day before."""
	drafts = frappe.get_all(
		"PLM Document",
		filters={"state": "Draft", "version": [">", 0], "checked_out_by": ["is", "not set"], "is_sample": 0},
		fields=["name", "title", "version"],
	)
	versions = frappe.get_all(
		"PLM Document Version",
		filters={"parent": ["in", [d["name"] for d in drafts] or [""]], "parenttype": "PLM Document"},
		fields=["parent", "version", "checked_in_on"],
	)
	waiting = notify.checked_in_the_day_before(drafts, versions, now_datetime())
	if not waiting:
		return
	holders = users_by_role(["PLM Document Controller", "PLM Manager"])
	users = holders.get("PLM Document Controller") or holders.get("PLM Manager")
	if users:
		_send(
			about="PLM Document",
			recipients=users,
			subject=notify.waiting_for_release_subject(len(waiting)),
			message="<br>".join(
				linked("%s - %s" % (d["name"], d["title"]), "PLM Document", d["name"]) for d in waiting),
		)


def remind_due_releases(ecos):
	"""One mail to the PLM Managers about approved changes whose effective date has arrived."""
	managers = ecos and users_by_role(["PLM Manager"])["PLM Manager"]
	if managers:
		_send(
			about="PLM ECO",
			recipients=managers,
			subject=notify.due_releases_subject(len(ecos)),
			message="<br>".join(
				linked("%s - %s, effective %s" % (e["name"], e["title"], frappe.utils.formatdate(e["effective_date"])),
					"PLM ECO", e["name"]) for e in ecos),
		)


def remind_due_tasks():
	"""Daily scheduler job: one mail to each person about their open tasks that are due or late.

	The PLM Managers get those of a person who can no longer act on them.
	"""
	tasks = frappe.get_all("PLM ECO Task", filters={
		"parenttype": "PLM ECO", "status": "Open", "assigned_to": ["is", "set"],
		"due_date": ["<=", frappe.utils.nowdate()]},
		fields=["parent", "subject", "assigned_to", "due_date"], order_by="due_date")
	ecos = {e["name"]: e for e in frappe.get_all(
		"PLM ECO", filters={"name": ["in", [t["parent"] for t in tasks] or [""]],
			"state": ["not in", list(notify.STATES_WITHOUT_TASKS)]}, fields=["name", "title"])}
	lines = {}
	for task in tasks:
		# Frappe's "<=" also finds the tasks without a date.
		if not task["due_date"] or task["parent"] not in ecos:
			continue
		user = task["assigned_to"]
		text = "%s: %s, due %s" % (ecos[task["parent"]]["title"], task["subject"],
			frappe.utils.formatdate(task["due_date"]))
		recipients = user_or_managers(user)
		if recipients == [user] and not _can_open_changes(user):
			recipients = users_by_role(["PLM Manager"])["PLM Manager"]
		if recipients != [user]:
			text += ", assigned to %s" % _person(user)
		for recipient in recipients:
			lines.setdefault(recipient, []).append(linked(text, "PLM ECO", task["parent"]))
	for recipient, texts in lines.items():
		_send(
			about="PLM ECO",
			recipients=[recipient],
			subject=notify.due_tasks_subject(len(texts)),
			message="<br>".join(texts),
		)


def tell_release_failed(eco):
	"""The daily job does not retry a failed automatic release, so a manager must act."""
	managers = users_by_role(["PLM Manager"])["PLM Manager"]
	if not managers:
		return
	subject = "%s: automatic release failed" % eco.name
	_send(
		recipients=managers,
		subject=subject,
		message='%s<br>The reason is in a comment on the change order.<br><a href="%s">%s</a>' % (
			escape(subject), escape(frappe.utils.get_url_to_form("PLM ECO", eco.name)), escape(eco.name)),
		reference_doctype="PLM ECO",
		reference_name=eco.name,
		now=False,
	)
