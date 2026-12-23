# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime

from chatnext_plm.logic import eco_logic, eco_release, persona

# Read-only flags on fields are a form hint only, so these are enforced here.
APPROVAL_FIELDS = ("approver_role", "user", "decision", "comment", "decided_on")
ITEM_FIELDS = ("item_revision_from", "item_revision_to", "bom_from", "bom_to", "change_description")


def _snapshot(rows, fields):
	return [tuple(str(r.get(f) or "")[:19] if f == "decided_on" else r.get(f) or None for f in fields)
		for r in rows or []]


class PLMECO(Document):
	"""Engineering change order. State rules live in chatnext_plm.logic.eco_logic."""

	def validate(self):
		before = self.get_doc_before_save()
		old_state = before.state if before else eco_logic.DRAFT
		if not self.state:
			self.state = eco_logic.DRAFT
		if before:
			self._guard_changes(before)
		else:
			# Approval rows are only ever built on submission.
			self.approvals = []
		# Written by refresh_impact (db_set) and by release, never by a save payload;
		# release_blockers trusts impact_summary.
		self.impact_summary = before.impact_summary if before else None
		self.released_on = before.released_on if before else None
		self._check_items()
		if old_state != self.state:
			self._on_state_change(old_state)

	def _guard_changes(self, before):
		if not (self.flags.get("plm_decided") or self.flags.get("plm_reassigned")):
			if _snapshot(before.approvals, APPROVAL_FIELDS) != _snapshot(self.approvals, APPROVAL_FIELDS):
				frappe.throw(_("Approvals can only be changed by approving or rejecting."))
		if before.state != eco_logic.DRAFT and (
			before.eco_type != self.eco_type
			or before.reason != self.reason
			or _snapshot(before.affected_items, ITEM_FIELDS) != _snapshot(self.affected_items, ITEM_FIELDS)
		):
			frappe.throw(_("ECO Type, reason and affected items can only be changed in Draft."))

	def record_decision(self, decision, comment=None):
		"""Decide the caller's pending row; move the ECO on once the rows allow it."""
		if self.state != eco_logic.IN_APPROVAL:
			frappe.throw(_("ECO is not in approval"))
		try:
			updated = persona.apply_decision(
				[r.as_dict() for r in self.approvals], frappe.session.user, frappe.get_roles(),
				decision, comment, now_datetime())
		except PermissionError as e:
			frappe.throw(_(str(e)), frappe.PermissionError)
		except ValueError as e:
			frappe.throw(_(str(e)))
		for row, new in zip(self.approvals, updated):
			if row.decision != new["decision"]:
				for field in ("decision", "comment", "decided_on", "user"):
					setattr(row, field, new[field])
		status = eco_logic.approval_status(updated)
		self.state = {"approved": eco_logic.APPROVED, "rejected": eco_logic.REJECTED}.get(
			status, eco_logic.IN_APPROVAL)
		self.flags.plm_decided = True
		# Callers hold an approver role; they need no general write access.
		self.save(ignore_permissions=True)
		return self.state

	def _check_items(self):
		rows = [r.as_dict() for r in self.affected_items]
		problems = eco_logic.validate_affected_items(rows)
		if problems:
			frappe.throw("<br>".join(problems), title=_("Invalid affected items"))

	def _on_state_change(self, old_state):
		eco_logic.assert_transition(old_state, self.state)
		if self.state == eco_logic.SUBMITTED:
			self._build_approvals()
			self.state = eco_logic.IN_APPROVAL
		elif old_state == eco_logic.IN_APPROVAL and not self.flags.get("plm_decided") and self.state in (
			eco_logic.APPROVED,
			eco_logic.REJECTED,
		):
			self._record_decision(
				"Approved" if self.state == eco_logic.APPROVED else "Rejected"
			)
		elif self.state == eco_logic.DRAFT and old_state == eco_logic.REJECTED:
			self.approvals = []
		elif self.state == eco_logic.RELEASED:
			self._check_release()

	def _build_approvals(self):
		roles = frappe.get_all(
			"PLM ECO Type Role",
			filters={"parent": self.eco_type, "parenttype": "PLM ECO Type"},
			pluck="role",
			order_by="idx",
		)
		if not roles:
			frappe.throw(_("ECO Type {0} has no approver roles").format(self.eco_type))
		self.approvals = []
		for row in eco_logic.build_approval_rows(roles):
			self.append("approvals", row)

	def _record_decision(self, requested):
		rows = [r.as_dict() for r in self.approvals]
		comment = frappe.flags.get("plm_eco_comment") or _("Decided via workflow action")
		view = [dict(r) for r in rows]
		new_state = eco_logic.apply_decision(
			view, frappe.get_roles(), requested, user=frappe.session.user, comment=comment
		)
		for row, done in zip(self.approvals, view):
			if row.decision != done["decision"]:
				row.decision = done["decision"]
				row.user = frappe.session.user
				row.comment = comment
				row.decided_on = now_datetime()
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
		_rows, plan = self._release_plan()
		if plan["errors"]:
			frappe.throw("<br>".join(plan["errors"]), title=_("Cannot release"))
		self.released_on = now_datetime()

	def on_update(self):
		before = self.get_doc_before_save()
		if self.state == eco_logic.RELEASED and (not before or before.state != self.state):
			self._release_affected_items()

	def _release_plan(self):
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
			for b in frappe.get_all("PLM BOM", filters={"name": ["in", list(bom_names)]}, fields=["name", "state"])
		}
		return rows, eco_release.plan_release(self.name, rows, revisions, boms)

	def _release_affected_items(self):
		"""Release target revisions (the plan is validated at release time), then BOMs."""
		rows, plan = self._release_plan()
		if plan["errors"]:
			frappe.throw("<br>".join(plan["errors"]), title=_("Cannot release"))
		now = now_datetime()
		for name, state in plan["revisions"].items():
			values = {"state": state}
			if state == "Released":
				values.update({"released_on": now, "eco": self.name})
			frappe.db.set_value("PLM Item Revision", name, values)
		self._release_affected_boms()
		for method in frappe.get_hooks("chatnext_plm_on_eco_release"):
			frappe.get_attr(method)(self)


	def _release_affected_boms(self):
		"""Release bom_to (sub-assemblies first) and obsolete bom_from."""
		from chatnext_plm.chatnext_plm import bom_data
		from chatnext_plm.logic import bom as bom_logic

		targets = {r.bom_to for r in self.affected_items if r.bom_to}
		if not targets:
			return
		rev_of = {b: frappe.db.get_value("PLM BOM", b, "item_revision") for b in targets}
		structure = bom_data.load_structure(states=bom_data.ACTIVE_STATES)
		by_rev = {rev: b for b, rev in rev_of.items()}
		try:
			order = bom_logic.release_order(structure, list(by_rev))
		except bom_logic.BOMCycleError as e:
			frappe.throw(str(e))
		frappe.flags.plm_eco_release = True
		try:
			for rev in order:
				bom = frappe.get_doc("PLM BOM", by_rev[rev])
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


@frappe.whitelist()
def decide(name, decision, comment=None):
	"""Approve or reject an ECO in approval as the current user (role-checked)."""
	if decision not in ("Approved", "Rejected"):
		frappe.throw(_("Decision must be Approved or Rejected"))
	doc = frappe.get_doc("PLM ECO", name)
	doc.check_permission("write")
	return doc.record_decision(decision, comment)


@frappe.whitelist()
def release(name):
	"""Release an Approved ECO."""
	doc = frappe.get_doc("PLM ECO", name)
	doc.check_permission("write")
	if "PLM Manager" not in frappe.get_roles() and "System Manager" not in frappe.get_roles():
		frappe.throw(_("Only a PLM Manager can release an ECO"), frappe.PermissionError)
	doc.state = eco_logic.RELEASED
	doc.save()
	return doc.state
