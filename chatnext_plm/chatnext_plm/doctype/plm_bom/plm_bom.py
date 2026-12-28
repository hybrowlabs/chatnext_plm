# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.

import frappe
from frappe import _
from frappe.model.document import Document

from chatnext_plm.api.guard import require_names
from chatnext_plm.chatnext_plm import approvals, bom_data
from chatnext_plm.logic import bom as bom_logic
from chatnext_plm.logic import bom_types
from chatnext_plm.logic import effectivity
from chatnext_plm.logic import revision as revision_logic


#: What is locked with the lines once a BOM leaves Draft.
HEADER_FIELDS = ("effective_from", "effective_to", "serial_from", "serial_to", "lot_from", "lot_to",
				 "source_bom", "source_bom_modified", "bom_metadata_json")
#: Written only by the server, with direct database writes.
SYNC_FIELDS = ("erpnext_bom", "sync_status", "sync_error", "sync_attempts", "last_sync_attempt")

#: Explode shows whole levels up to this many rows.
MAX_EXPLODE_ROWS = 5000


class PLMBOM(Document):
	"""Engineering/manufacturing BOM for one item revision."""

	def autoname(self):
		# BOMs from before types were in the name keep "BOM-<revision>".
		self.name = bom_types.bom_name(self.item_revision, self.bom_type, self.get("plant"))

	def validate(self):
		before = None if self.is_new() else self.get_doc_before_save()
		assign_line_ids(self.lines, before.lines if before else ())
		self._check_lines()
		self._check_effectivity()
		self._check_cycle()
		self._check_state()
		# Released content is frozen, so data released before this rule must still save.
		if self.state in bom_data.ACTIVE_STATES and not (before and before.state == "Released"):
			self._check_whole_quantities()

	def on_update(self):
		before = self.get_doc_before_save()
		if self.state == "Released" and before and before.state != "Released":
			bom_data.retire_replaced_boms(self.item_revision)

	def _line_dicts(self):
		return [l.as_dict() for l in self.lines]

	def _check_lines(self):
		if not self.lines:
			frappe.throw(_("A BOM needs at least one line"))
		# A retired BOM is let through, so that an old bad value does not block retiring it.
		retiring = self.state in ("Obsolete", "Cancelled")
		if not retiring and float(self.quantity or 0) <= 0:
			frappe.throw(_("The BOM quantity must be greater than zero"))
		for l in self.lines:
			if (l.qty or 0) <= 0:
				frappe.throw(_("Row {0}: quantity must be greater than zero").format(l.idx))
			if not retiring and float(l.scrap_percent or 0) < 0:
				frappe.throw(_("Row {0}: scrap cannot be negative").format(l.idx))
			if l.component_type == "PLM Item Revision" and l.component == self.item_revision:
				frappe.throw(_("Row {0}: a BOM cannot contain its own item revision").format(l.idx))

	def _check_effectivity(self):
		found = effectivity.problems(self)
		for l in self.lines:
			found += [_("Row {0}: {1}").format(l.idx, problem) for problem in effectivity.problems(l)]
		if found:
			frappe.throw("<br>".join(found))

	def _check_whole_quantities(self):
		"""ERPNext refuses these, so a released BOM with one would never sync."""
		for l in self.lines:
			doctype = "Item" if l.component_type == "Item" else "PLM Item Revision"
			uom = l.uom or frappe.db.get_value(doctype, l.component, "stock_uom")
			if float(l.qty) == round(float(l.qty)):
				continue
			if uom and frappe.db.get_value("UOM", uom, "must_be_whole_number"):
				frappe.throw(_("Row {0}: quantity {1} must be a whole number for {2}").format(l.idx, l.qty, uom))

	def _check_cycle(self):
		structure = bom_data.structure_below([self.item_revision], bom_data.ACTIVE_STATES,
			extra={self.item_revision: self._line_dicts()}, every_type=True)
		cycle = bom_logic.find_cycle(structure, self.item_revision)
		if cycle:
			frappe.throw(_("BOM cycle detected: {0}").format(" -> ".join(cycle)))

	def _check_state(self):
		if self.is_new():
			self._check_only_one()
			# Adoption of existing ERPNext BOMs keeps their lifecycle state;
			# otherwise new BOMs always start as Draft.
			if not frappe.flags.get("plm_adopting"):
				self.state = "Draft"
				self.eco = None
				# A duplicated record carries these over and would never sync its own BOM.
				self.erpnext_bom = self.sync_error = self.last_sync_attempt = None
				self.sync_status, self.sync_attempts = "Not Synced", 0
			return
		before = self.get_doc_before_save()
		old = before.state if before else "Draft"
		if before:
			# Restored, not refused: a form left open while a sync ran holds old values.
			for field in SYNC_FIELDS:
				self.set(field, before.get(field))
			self._check_content(before, old)
		if old == self.state:
			return
		# An ECO release may take a Draft/In Review BOM straight to Released.
		eco_release = (
			frappe.flags.get("plm_eco_release") and self.state == "Released" and old in ("Draft", "In Review")
		)
		if not eco_release:
			approvals.refuse_alone("bom_to", self.name, self.state)
			try:
				revision_logic.check_transition(old, self.state)
			except ValueError as e:
				frappe.throw(str(e))
			if not revision_logic.role_may_transition(old, self.state, frappe.get_roles()):
				frappe.throw(_("Your role cannot move a BOM from {0} to {1}").format(old, self.state))
		if self.state == "Released":
			self._check_revision_current()
			self._check_components_released()
			self._check_items_usable()

	def _check_only_one(self):
		"""For a new BOM. Its name is already set, so it equals that of a BOM it duplicates."""
		for other in frappe.get_all(
			"PLM BOM", filters={"item_revision": self.item_revision}, fields=["name", "bom_type", "plant"]):
			if bom_types.key(other) == bom_types.key(self):
				kind, plant = bom_types.key(self)
				frappe.throw(_("{0} already has a {1} BOM for {2}: {3}").format(
					self.item_revision, _(kind), plant or _("all plants"), other.name))

	def _check_content(self, before, old):
		"""Read-only fields are only enforced by the form, so enforce them here."""
		# The name is derived from the item revision.
		if before.item_revision != self.item_revision:
			frappe.throw(_("The item revision of a BOM cannot be changed"))
		# So is the type, and it decides what the ERPNext sync may replace.
		if bom_types.kind(before.bom_type) != bom_types.kind(self.bom_type):
			frappe.throw(_("The type of a BOM cannot be changed; delete the draft and create another"))
		if (before.get("plant") or None) != (self.get("plant") or None):
			frappe.throw(_("The plant of a BOM cannot be changed; delete the draft and create another"))
		eco_release = frappe.flags.get("plm_eco_release")
		if not eco_release and (before.eco or None) != (self.eco or None):
			frappe.throw(_("The ECO of a BOM is set by its release"))
		if (
			float(before.quantity or 0) != float(self.quantity or 0)
			or revision_logic.changed_fields(before, self, HEADER_FIELDS)
			or self._lines_changed(before)
		):
			if old != "Draft":
				frappe.throw(_("Only Draft BOMs can be edited; create a new revision through an ECO"))
			approvals.refuse_edit("bom_to", self.name)

	def on_trash(self):
		# A Cancelled BOM was never released, and it holds the revision's only BOM name.
		if self.state not in ("Draft", "Cancelled"):
			frappe.throw(_("Only a Draft or Cancelled BOM can be deleted"))
		# Where a copy came from is a note; it must not keep the source from being deleted.
		for name in frappe.get_all("PLM BOM", filters={"source_bom": self.name}, pluck="name"):
			frappe.db.set_value("PLM BOM", name, "source_bom", None, update_modified=False)

	def _lines_changed(self, before):
		# The line id is assigned by the server, so it is not an edit.
		keys = [k for k in bom_logic.LINE_FIELDS if k != "bom_line_id"]
		return [revision_logic.field_values(l, keys) for l in before.lines] != [
			revision_logic.field_values(l, keys) for l in self.lines]

	def _check_revision_current(self):
		"""Its sync would replace the Item's default BOM with a superseded structure."""
		state = frappe.db.get_value("PLM Item Revision", self.item_revision, "state")
		if state in ("Obsolete", "Cancelled"):
			frappe.throw(_("{0} is {1}; its BOM cannot be released").format(self.item_revision, _(state)))

	def _check_components_released(self):
		bad = []
		for l in self.lines:
			if l.component_type != "PLM Item Revision":
				continue
			state = frappe.db.get_value("PLM Item Revision", l.component, "state")
			if state != "Released":
				bad.append("{0} ({1})".format(l.component, state))
		if bad:
			frappe.throw(_("Components must be Released first: {0}").format(", ".join(bad)))

	def _check_items_usable(self):
		"""ERPNext refuses these, so the released BOM would never sync."""
		refused = bom_data.refused_items(self.lines)
		if refused:
			frappe.throw(_("ERPNext does not accept these Items on a BOM: {0}").format(
				", ".join("{0} ({1})".format(code, why) for code, why in sorted(refused.items()))))


def assign_line_ids(lines, before):
	"""Give every line an id that stays with it, also into copies for later revisions.

	A stored line keeps its own id whatever is sent; a duplicated row gets a new one.
	"""
	stored = {l.get("name"): l.get("bom_line_id") for l in before if l.get("bom_line_id")}
	taken = {stored[l.get("name")] for l in lines if l.get("name") in stored}
	for line in lines:
		if line.get("name") in stored:
			line.bom_line_id = stored[line.get("name")]
			continue
		if not line.get("bom_line_id") or line.get("bom_line_id") in taken:
			line.bom_line_id = frappe.generate_hash(length=10)
		taken.add(line.bom_line_id)


@frappe.whitelist(methods=["POST"])
def copy_previous(item_revision):
	"""Give a Draft revision Draft copies of the previous revision's BOMs; return one's name.

	Only types and plants the revision has no BOM for are copied, so a repeat is harmless.
	The name is that of the Manufacturing BOM among the copies, or among the revision's own
	BOMs when there is nothing to copy.
	"""
	require_names(item_revision)
	revision = frappe.get_doc("PLM Item Revision", item_revision)
	revision.check_permission("read")
	own = frappe.get_all(
		"PLM BOM", filters={"item_revision": revision.name}, fields=["name", "bom_type", "plant", "state"])
	previous = []
	if revision.state == "Draft" and revision.previous_revision:
		previous = frappe.get_all(
			"PLM BOM", filters={"item_revision": revision.previous_revision, "state": ["!=", "Cancelled"]},
			fields=["name", "bom_type", "plant"])
	taken = {bom_types.key(b) for b in own}
	missing = [b for b in previous if bom_types.key(b) not in taken]
	if missing:
		copies = [dict(b, name=copy_to(revision, b.name)) for b in missing]
		return bom_types.preferred(copies)["name"]
	existing = bom_types.preferred(own)
	if existing:
		frappe.get_doc("PLM BOM", existing.name).check_permission("read")
		return existing.name
	if revision.state != "Draft":
		frappe.throw(_("A BOM can only be copied to a Draft revision"))
	frappe.throw(_("The previous revision has no BOM to copy"))


def copy_to(revision, bom_name, bom_type=None):
	"""A Draft copy of a BOM for this revision, of the same type or another one."""
	source = frappe.get_doc("PLM BOM", bom_name)
	source.check_permission("read")
	frappe.has_permission("PLM BOM", "create", throw=True)
	doc = frappe.new_doc("PLM BOM")
	doc.item_revision = revision.name
	doc.bom_type = bom_type or source.bom_type
	doc.plant = source.plant
	doc.quantity = source.quantity
	doc.source_bom = source.name
	doc.source_bom_modified = source.modified
	for line in source.lines:
		doc.append("lines", {field: line.get(field) for field in bom_logic.LINE_FIELDS})
	doc.insert()
	return doc.name


@frappe.whitelist()
def explode(name, qty=1):
	"""Multi-level explosion of a PLM BOM (permission checked)."""
	require_names(name)
	doc = frappe.get_doc("PLM BOM", name)
	doc.check_permission("read")
	rows, note = bom_data.explode(doc, MAX_EXPLODE_ROWS, qty)
	if note:
		frappe.msgprint(note)
	return rows
