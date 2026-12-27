# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

import json
from html import escape

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate, now_datetime

from chatnext_plm import extensions
from chatnext_plm.api.guard import readable_refusals
from chatnext_plm.chatnext_plm import bom_data, impact, notifications, practice
from chatnext_plm.logic import eco_logic, eco_release
from chatnext_plm.logic import impact as impact_logic
from chatnext_plm.api.guard import require_names


AUTO_RELEASE = "chatnext_plm.chatnext_plm.doctype.plm_eco.plm_eco.auto_release"
FAILED_COMMENT = "Automatic release failed"
MANAGER_ROLES = {"PLM Manager", "PLM Administrator", "System Manager"}


class PLMECO(Document):
	"""Engineering change order. State rules live in chatnext_plm.logic.eco_logic."""

	def validate(self):
		before = self.get_doc_before_save()
		old_state = before.state if before else eco_logic.DRAFT
		if not self.state:
			self.state = eco_logic.DRAFT
		self._fill_boms(before)
		self._guard_content(before)
		self._check_items(before)
		self._check_source(before)
		self._check_effectivity(before)
		if old_state != self.state:
			self._on_state_change(old_state)

	def _guard_content(self, before):
		"""read_only is a form hint only, so direct API writes are checked here."""
		if not before:
			self.approvals = []
			self.released_on = None
			self.release_changes = None
			self.submitted_on = None
			self.impact_summary = None
			self.impact_json = None
			return
		# Written by submission, refresh_impact and release, never by a save payload.
		self.released_on = before.released_on
		self.release_changes = before.get("release_changes")
		self.submitted_on = before.get("submitted_on")
		self.impact_summary = before.impact_summary
		self.impact_json = before.get("impact_json")
		if eco_logic.impact_key(self.as_dict().get("affected_items")) != eco_logic.impact_key(
				before.as_dict().get("affected_items")):
			self.impact_summary = None
			self.impact_json = None
		if not frappe.flags.get("plm_approvals_by_server"):
			old = [r.as_dict() for r in before.approvals]
			if eco_logic.approvals_key([r.as_dict() for r in self.approvals]) != eco_logic.approvals_key(old):
				frappe.throw(_("Approvals can only be recorded through a decision"))
			for row, saved in zip(self.approvals, before.approvals):
				row.decided_on = saved.decided_on
				row.practice = saved.get("practice")
		if before.state != eco_logic.DRAFT and eco_logic.content_key(self.as_dict()) != eco_logic.content_key(before.as_dict()):
			frappe.throw(_("The type, reason, requester, change request, class, effectivity and affected items can only be changed while the ECO is a Draft"))
		if before.state != eco_logic.DRAFT and _date(before.get("effective_date")) != _date(self.get("effective_date")):
			if before.state in eco_logic.TERMINAL_STATES:
				frappe.throw(_("The Effective Date cannot be changed once the ECO is Released or Cancelled"))
			# The daily job releases on this date, so moving it is a release decision.
			if not MANAGER_ROLES.intersection(frappe.get_roles()):
				frappe.throw(_("Only a PLM Manager can change the Effective Date once the ECO has left Draft"))

	def _check_source(self, before):
		"""An ECO answers an Approved change request, and a request has one live ECO."""
		source = self.get("source_ecr")
		if not source or self.state == eco_logic.CANCELLED or (before and before.get("source_ecr") == source):
			return
		# The row lock makes a second ECO for the same request wait for this one. Only the locked
		# row is up to date after the wait: other reads still show the start of the transaction.
		request = frappe.db.get_value("PLM ECR", source, ["state", "linked_eco"], as_dict=True, for_update=True)
		if not request or request.state != "Approved":
			frappe.throw(_("Change request {0} is not Approved").format(source))
		other = frappe.db.get_value("PLM ECO", {
			"source_ecr": source, "name": ["!=", self.name or ""], "state": ["!=", eco_logic.CANCELLED]})
		linked = request.linked_eco
		if linked and linked != self.name and frappe.db.get_value("PLM ECO", linked, "state") != eco_logic.CANCELLED:
			other = linked
		if other:
			frappe.throw(_("Change request {0} is already answered by {1}").format(source, other))

	def _link_source(self, before):
		old = before.get("source_ecr") if before else None
		new = self.get("source_ecr") if self.state != eco_logic.CANCELLED else None
		if old and old != new:
			self._unlink_source(old)
		if new:
			frappe.db.set_value("PLM ECR", new, "linked_eco", self.name)

	def _unlink_source(self, source):
		if source and frappe.db.get_value("PLM ECR", source, "linked_eco") == self.name:
			frappe.db.set_value("PLM ECR", source, "linked_eco", None)

	def _editable(self, before):
		return not before or before.state == eco_logic.DRAFT

	def _fill_boms(self, before):
		"""Release only releases the BOMs named on the rows, so approvers must see them there."""
		if not self._editable(before) or self.state == eco_logic.CANCELLED:
			return
		rows = [r.as_dict() for r in self.affected_items]
		names = {r.get(f) for r in rows for f in ("item_revision_from", "item_revision_to")} - {None, ""}
		if not names:
			return
		picked = [r.get(f) for r in rows for f in ("bom_from", "bom_to") if r.get(f)]
		boms = frappe.get_all(
			"PLM BOM", or_filters={"item_revision": ["in", sorted(names)], "name": ["in", picked or [""]]},
			fields=["name", "item_revision", "state", "bom_type", "plant"],
		)
		for row, (bom_from, bom_to) in zip(self.affected_items, eco_release.affected_boms(rows, boms)):
			row.bom_from, row.bom_to = bom_from, bom_to

	def _check_items(self, before):
		rows = [r.as_dict() for r in self.affected_items]
		problems = eco_logic.validate_affected_items(rows)
		# Only while the items can still be edited, so a frozen ECO can still be cancelled.
		targets = {r.get("item_revision_to") for r in rows} - {None, ""}
		if self._editable(before) and self.state != eco_logic.CANCELLED and targets:
			sources = {r.get("item_revision_from") for r in rows} - {None, ""}
			revisions = {r.name: r for r in frappe.get_all(
				"PLM Item Revision", filters={"name": ["in", sorted(targets | sources)]},
				fields=["name", "part_number", "state"],
			)}
			problems += eco_release.shared_part_errors(sorted(targets), revisions)
			problems += eco_release.row_errors(rows, revisions)
		if problems:
			frappe.throw("<br>".join(problems), title=_("Invalid affected items"))

	def _check_effectivity(self, before):
		if not self._editable(before) or self.state == eco_logic.CANCELLED:
			return
		problems = eco_logic.effectivity_errors(self.as_dict())
		if problems:
			frappe.throw("<br>".join(_(p) for p in problems), title=_("Invalid effectivity"))

	def _on_state_change(self, old_state):
		with readable_refusals():
			eco_logic.assert_transition(old_state, self.state)
		if self.state == eco_logic.SUBMITTED or (old_state, self.state) == (eco_logic.DRAFT, eco_logic.IN_APPROVAL):
			self._build_approvals()
			self.state = eco_logic.IN_APPROVAL
			self.submitted_on = now_datetime()
			# What the approvers decide on; refresh_impact will not overwrite it.
			collected = impact.collect_impact(self)
			self.impact_summary = impact_logic.format_summary(collected)
			self.impact_json = json.dumps(collected, default=str)
		elif old_state == eco_logic.IN_APPROVAL and self.state in (
			eco_logic.APPROVED,
			eco_logic.REJECTED,
		):
			decision = "Approved" if self.state == eco_logic.APPROVED else "Rejected"
			if not frappe.flags.get("plm_approvals_by_server"):
				self._record_decision(decision)
			elif eco_logic.approval_status([r.as_dict() for r in self.approvals]) != decision.lower():
				frappe.throw(_("The recorded approvals do not support this decision"))
		elif self.state == eco_logic.DRAFT and old_state == eco_logic.REJECTED:
			self._keep_decisions()
			self.approvals = []
		elif self.state == eco_logic.RELEASED:
			self._check_release()

	def _keep_decisions(self):
		"""The next round replaces the approval rows, so the last one goes to the timeline."""
		lines = [
			escape("{0}: {1} ({2}) {3}".format(r.get("approver_role"), r.get("decision"),
				r.get("user") or "", r.get("comment") or ""))
			for r in (row.as_dict() for row in self.approvals)
			if (r.get("decision") or eco_logic.PENDING) != eco_logic.PENDING
		]
		if lines:
			self.add_comment("Comment", _("Returned to Draft after rejection:") + "<br>" + "<br>".join(lines))

	def _build_approvals(self):
		configured = frappe.get_all(
			"PLM ECO Type Role",
			filters={"parent": self.eco_type, "parenttype": "PLM ECO Type"},
			fields=["role", "stage"],
			order_by="idx",
		)
		roles = [r.role for r in configured]
		if not roles:
			frappe.throw(_("ECO Type {0} has no approver roles").format(self.eco_type))
		existing = [r.as_dict() for r in self.approvals]
		self.approvals = []
		stages = {r.role: r.stage for r in configured}
		for row in eco_logic.build_approval_rows(roles, existing, stages):
			self.append("approvals", row)
		self._warn_undecidable()

	def _warn_undecidable(self):
		"""Not an error: the role can still be granted while the ECO waits."""
		roles = [r.approver_role for r in self.approvals if r.decision == eco_logic.PENDING]
		missing = eco_logic.roles_without_decider(
			roles,
			notifications.users_by_role([*roles, *eco_logic.DECIDER_ROLES]),
			[] if practice.allows(self.name) else [self.get("owner"), self.get("requested_by")],
		)
		if missing:
			frappe.msgprint(
				_("No user can decide the approval for: {0}. A user needs that role and the "
				  "PLM Approver, PLM Quality Manager or PLM Manager role, and must not have "
				  "created or requested this ECO.").format(", ".join(missing)),
				indicator="orange",
			)

	def _record_decision(self, requested):
		is_practice = practice.check_decision(self)
		rows = [r.as_dict() for r in self.approvals]
		comment = (frappe.flags.get("plm_eco_comment") or "").strip()
		if requested == "Rejected" and not comment:
			frappe.throw(_("Give a reason for rejecting; use Reject on the ECO form"))
		comment = comment or _("Decided via workflow action")
		view = [dict(r) for r in rows]
		with readable_refusals():
			new_state = eco_logic.apply_decision(
				view, frappe.get_roles(), requested, user=frappe.session.user, comment=comment
			)
		for row, done in zip(self.approvals, view):
			if row.decision != done["decision"]:
				row.decision = done["decision"]
				row.user = frappe.session.user
				row.comment = comment
				row.decided_on = now_datetime()
				row.practice = int(is_practice)
		self.state = new_state

	def _check_release(self):
		eco_type = frappe.db.get_value(
			"PLM ECO Type", self.eco_type, "requires_impact_analysis"
		)
		problems = eco_logic.release_blockers(
			eco_logic.APPROVED,
			[r.as_dict() for r in self.approvals],
			[r.as_dict() for r in self.affected_items],
			requires_impact=bool(eco_type),
			impact_summary=self.impact_summary,
		)
		if problems:
			frappe.throw("<br>".join(problems), title=_("Cannot release"))
		if any(r.get("practice") for r in self.approvals) and not practice.allows(self.name):
			frappe.throw(_("This change was approved in practice mode. It can only be released while practice mode "
				"is on and every record in it is sample data. Cancel it and raise a new change."),
				title=_("Cannot release"))
		_rows, plan = self._release_plan()
		if plan["errors"]:
			frappe.throw("<br>".join(plan["errors"]), title=_("Cannot release"))
		self.released_on = now_datetime()
		# Read before anything is written: afterwards the plan is empty and old states are gone.
		self.release_changes = json.dumps(eco_release.planned_changes(plan, _locked_value))

	def on_trash(self):
		if self.state != eco_logic.DRAFT:
			frappe.throw(_("Only a Draft ECO can be deleted; its approval history is kept."))
		self._unlink_source(self.get("source_ecr"))  # runs before Frappe's linked-record check

	def on_update(self):
		before = self.get_doc_before_save()
		self._link_source(before)
		if self.state == eco_logic.RELEASED and (not before or before.state != self.state):
			self._release_affected_items()
		if self.state == eco_logic.APPROVED and (not before or before.state != self.state):
			self._queue_auto_release()

	def _queue_auto_release(self):
		"""After commit, so a release that fails never takes the approval with it."""
		if frappe.db.get_value("PLM ECO Type", self.eco_type, "auto_release"):
			frappe.enqueue(AUTO_RELEASE, name=self.name, enqueue_after_commit=True)

	def _release_plan(self, lock=True):
		"""What a release changes. A preview passes ``lock=False``: it must not hold up others."""
		rows = [r.as_dict() for r in self.affected_items]
		names = {r.get("item_revision_to") for r in rows} | {r.get("item_revision_from") for r in rows}
		names.discard(None)
		revisions = {}
		parts = set()
		for rec in frappe.get_all(
			"PLM Item Revision", filters={"name": ["in", list(names)]},
			fields=["name", "state", "part_number", "eco"],
		):
			revisions[rec.name] = dict(rec)
			parts.add(rec.part_number)
		if parts:
			for rec in frappe.get_all(
				"PLM Item Revision", filters={"part_number": ["in", list(parts)]},
				fields=["name", "state", "part_number", "eco"],
			):
				revisions.setdefault(rec.name, dict(rec))
		bom_names = {r.get("bom_to") for r in rows} | {r.get("bom_from") for r in rows}
		bom_names.discard(None)
		boms = {
			b.name: dict(b)
			for b in frappe.get_all(
				"PLM BOM", filters={"name": ["in", list(bom_names)]}, fields=["name", "state", "bom_type", "plant"])
		}
		if lock:
			# The release writes these states directly, so a change saved since the reads above
			# must be seen, and none may follow. Only a locked read is current. Sorted, so that
			# two releases wait for each other instead of blocking each other.
			for doctype, records in (("PLM Item Revision", revisions), ("PLM BOM", boms)):
				for name in sorted(records):
					records[name]["state"] = _locked_value(doctype, name, "state")
		return rows, eco_release.plan_release(self.name, rows, revisions, boms)

	def _release_affected_items(self):
		"""Release target revisions (the plan is validated at release time), then BOMs."""
		rows, plan = self._release_plan()
		if plan["errors"]:
			frappe.throw("<br>".join(plan["errors"]), title=_("Cannot release"))
		now = now_datetime()
		for name, state in plan["revisions"].items():
			if state == "Released":
				extensions.guard_release("PLM Item Revision", name)
		for name, state in plan["revisions"].items():
			values = {"state": state}
			if state == "Released":
				values.update({"released_on": now, "eco": self.name})
			old = frappe.db.get_value("PLM Item Revision", name, "state")
			frappe.db.set_value("PLM Item Revision", name, values)
			extensions.state_written("PLM Item Revision", name, old, state)
		self._release_affected_boms()
		# A new BOM that was released before its revision is not saved above, so its old one is retired here.
		for name, state in plan["revisions"].items():
			if state == "Released":
				bom_data.retire_replaced_boms(name)
		for method in frappe.get_hooks("chatnext_plm_on_eco_release"):
			frappe.get_attr(method)(self)


	def _release_affected_boms(self):
		"""Release bom_to (sub-assemblies first) and obsolete bom_from."""
		from chatnext_plm.logic import bom as bom_logic

		targets = {r.bom_to for r in self.affected_items if r.bom_to}
		rev_of = {b: frappe.db.get_value("PLM BOM", b, "item_revision") for b in targets}
		by_rev = {}
		for b, rev in sorted(rev_of.items()):
			by_rev.setdefault(rev, []).append(b)
		structure = bom_data.structure_below(by_rev, bom_data.ACTIVE_STATES, every_type=True)
		try:
			order = bom_logic.release_order(structure, list(by_rev))
		except bom_logic.BOMCycleError as e:
			frappe.throw(str(e))
		frappe.flags.plm_eco_release = True
		try:
			for name in (name for rev in order for name in by_rev[rev]):
				bom = frappe.get_doc("PLM BOM", name)
				if bom.state in ("Draft", "In Review"):
					bom.state = "Released"
					bom.eco = self.name
					bom.save(ignore_permissions=True)
		finally:
			frappe.flags.plm_eco_release = False
		for row in self.affected_items:
			if row.bom_from and row.bom_from != row.bom_to:
				if frappe.db.get_value("PLM BOM", row.bom_from, "state") == "Released":
					frappe.db.set_value("PLM BOM", row.bom_from, "state", "Obsolete")
					extensions.state_written("PLM BOM", row.bom_from, "Released", "Obsolete")


def _locked_value(doctype, name, field):
	return frappe.db.get_value(doctype, name, field, for_update=True)


def _date(value):
	return getdate(value) if value else None


def auto_release(name):
	"""Background job for ECO types that release on approval. Not whitelisted."""
	frappe.set_user("Administrator")
	doc = frappe.get_doc("PLM ECO", name)
	if doc.state != eco_logic.APPROVED:
		return
	if doc.get("effective_date") and getdate(doc.effective_date) > getdate():
		doc.add_comment("Comment", _("Not released yet: effective from {0}. It is released automatically then; "
				"a PLM Manager can release it sooner.").format(doc.effective_date))
		return
	doc.state = eco_logic.RELEASED
	try:
		doc.save()
	except Exception as e:
		frappe.db.rollback()  # gate: ok - background job: undo the failed release before recording why
		if frappe.db.get_value("PLM ECO", name, "state") != eco_logic.APPROVED:
			return  # someone released or cancelled it while this job ran
		doc.add_comment("Comment", _(FAILED_COMMENT + ": {0}").format(e))
		frappe.log_error(title="ECO auto release failed")
		from chatnext_plm.chatnext_plm.notifications import tell_release_failed

		tell_release_failed(doc)


def release_due_ecos():
	"""Daily scheduler job: release what waited for its effective date. Not whitelisted.

	One job each, so a rollback cannot undo another release. The PLM Managers are told each
	day of the rest: what they release by hand, and what failed to release by itself.
	"""
	types = frappe.get_all("PLM ECO Type", filters={"auto_release": 1}, pluck="name")
	today = getdate()
	by_hand = []
	for eco in frappe.get_all(
			"PLM ECO", filters={"state": eco_logic.APPROVED, "effective_date": ["is", "set"]},
			fields=["name", "title", "eco_type", "effective_date"], order_by="effective_date, name"):
		if getdate(eco.effective_date) > today:
			continue
		if eco.eco_type in types and not frappe.db.exists("Comment", {
				"reference_doctype": "PLM ECO", "reference_name": eco.name,
				"content": ["like", FAILED_COMMENT + "%"]}):
			frappe.enqueue(AUTO_RELEASE, name=eco.name)
		else:
			by_hand.append(eco)
	notifications.remind_due_releases(by_hand)


@frappe.whitelist(methods=["POST"])
def decide(name, decision, comment=None):
	"""Approve or reject an ECO in approval as the current user (role-checked)."""
	require_names(name)
	if decision not in ("Approved", "Rejected"):
		frappe.throw(_("Decision must be Approved or Rejected"))
	doc = frappe.get_doc("PLM ECO", name)
	doc.check_permission("write")
	if doc.state != eco_logic.IN_APPROVAL:
		frappe.throw(_("ECO is not in approval"))
	frappe.flags.plm_eco_comment = comment
	doc.state = eco_logic.APPROVED if decision == "Approved" else eco_logic.REJECTED
	doc.save()
	return doc.state


@frappe.whitelist(methods=["POST"])
def finish_task(name, task):
	"""Set an open task of a change order to Done: for its holder, or a manager on their behalf.

	The workflow locks the form for most people after Draft, and a holder may only have read access.
	"""
	require_names(name, task)
	doc = frappe.get_doc("PLM ECO", name)
	doc.check_permission("read")
	row = next((t for t in doc.get("tasks") or [] if t.name == task and t.status == "Open"), None)
	if not row:
		frappe.throw(_("{0} has no such open task").format(name))
	if row.assigned_to != frappe.session.user and not MANAGER_ROLES.intersection(frappe.get_roles()):
		frappe.throw(_("Only the person who has this task, or a PLM Manager, can set it to Done"), frappe.PermissionError)
	row.status = "Done"
	doc.flags.ignore_permissions = True
	doc.save()
	return row.status


@frappe.whitelist(methods=["POST"])
def release(name):
	"""Release an Approved ECO."""
	require_names(name)
	doc = frappe.get_doc("PLM ECO", name)
	doc.check_permission("write")
	if "PLM Manager" not in frappe.get_roles() and "System Manager" not in frappe.get_roles():
		frappe.throw(_("Only a PLM Manager can release an ECO"), frappe.PermissionError)
	doc.state = eco_logic.RELEASED
	doc.save()
	return doc.state
