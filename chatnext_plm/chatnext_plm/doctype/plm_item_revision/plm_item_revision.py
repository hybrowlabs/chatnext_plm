# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.model.naming import make_autoname
from frappe.utils import now_datetime

from chatnext_plm import extensions
from chatnext_plm.api.guard import readable_refusals
from chatnext_plm.chatnext_plm import approvals, bom_data, part_classes, part_numbers
from chatnext_plm.logic import revision as rev
from chatnext_plm.logic import revision_diff as rdiff
from chatnext_plm.logic import revision_record as rrec
from chatnext_plm.logic import variants
from chatnext_plm.api.guard import require_names

MANAGER_ROLES = {"PLM Manager", "PLM Administrator", "System Manager"}
# Never edited by hand. State is excluded: the Workflow engine and the ECO release
# change it, and before_save validates every transition.
SYSTEM_FIELDS = ("previous_revision", "eco", "released_on", "revision", "part_number")
# Written only by the server, with direct database writes.
SYNC_FIELDS = ("erpnext_item", "sync_status", "sync_error", "sync_attempts",
               "last_sync_attempt", "adopted")


class PLMItemRevision(Document):
    """One revision of a part. Rules live in chatnext_plm.logic.revision."""

    def autoname(self):
        if not self.part_number:
            self.part_number = self._next_part_number()
        if not self.revision:
            existing = frappe.get_all(
                self.doctype, filters={"part_number": self.part_number}, pluck="revision")
            self.revision = _next_label(existing, self.revision_scheme)
        self.name = rev.make_name(self.part_number, self.revision)

    def _next_part_number(self):
        """Next number of the series that no part and no ERPNext Item already uses."""
        series = part_numbers.series_in_use()
        for _attempt in range(1000):
            number = make_autoname(series, doc=self)
            if not part_numbers.is_used(number):
                return number
        frappe.throw(_("No free part number in series {0}. Change it in PLM Settings.")
                     .format(series))

    def validate(self):
        self._validate_variant()
        # A retired or released part must stay savable when its class changes later.
        # The stored state, so the save that releases is still checked.
        stored = None if self.is_new() else self.get_doc_before_save()
        if not stored or stored.state in ("Draft", "In Review"):
            part_classes.validate_part(self)
        if self.is_new():
            if frappe.flags.get("plm_adopting"):
                # Adoption of existing ERPNext records keeps their lifecycle state.
                if self.state == "Released" and not self.released_on:
                    self.released_on = now_datetime()
                return
            if not self.flags.plm_internal:  # set by new_revision()
                self._refuse_live_part()
                self._refuse_unmanaged_item()
            self.state = "Draft"
            self.released_on = None
            self._clear_server_fields()
            return
        before = self.get_doc_before_save()
        if not before:
            return
        self.check_unit(before)  # also on release, whoever saves
        if not self.flags.plm_internal:
            self._guard(before)

    def check_unit(self, before):
        """ERPNext cannot change an Item's unit, so no revision may ask for another one."""
        if not rev.is_editable(before.state) and before.state != "In Review":
            return
        if self.state == "Cancelled":
            return
        items = frappe.get_all(self.doctype, filters={"part_number": self.part_number},
                               pluck="erpnext_item")
        item = next((i for i in items if i), None)
        unit = item and frappe.db.get_value("Item", item, "stock_uom")
        if unit and unit != self.stock_uom:
            frappe.throw(_("{0} is stocked in {1} in ERPNext, which cannot be changed. "
                           "Create a new part for {2}.").format(item, unit, self.stock_uom))

    def _refuse_live_part(self):
        """A typed part number must not add a revision behind new_revision()'s rules."""
        if not self.get("part_number"):
            return
        states = frappe.get_all(
            self.doctype, filters={"part_number": self.part_number}, pluck="state")
        if any(state != "Cancelled" for state in states):
            frappe.throw(_("Part {0} already exists. Use New revision on its Released revision, "
                           "or leave Part Number empty for a new part.").format(self.part_number))

    def _refuse_unmanaged_item(self):
        """The sync never takes over an Item that PLM does not manage, not even for a later revision."""
        number = self.get("part_number")
        item = number and frappe.db.get_value(
            "Item", number, ["plm_item_revision", "plm_lifecycle_state"], as_dict=True)
        if item and not (item.plm_item_revision or item.plm_lifecycle_state):
            frappe.throw(_("ERPNext already has an Item {0} that PLM does not manage. Adopt it in "
                           "PLM Settings, or use another part number.").format(number))

    def _clear_server_fields(self):
        """read_only is a form hint only, and a duplicated record carries these over."""
        for field in SYNC_FIELDS:
            self.set(field, None)
        self.sync_status, self.adopted, self.sync_attempts = "Not Synced", 0, 0
        self.eco = None
        if not self.flags.plm_internal:  # set by new_revision()
            self.previous_revision = None

    def _validate_variant(self):
        # Retiring a variant must not depend on its template still being Released.
        # A new record is always checked: its state is reset to Draft afterwards.
        if not self.is_new() and self.state in ("Obsolete", "Cancelled"):
            return
        if frappe.flags.get("plm_adopting"):
            return  # the adoption plan checked these rules for every record
        try:
            view = rrec.variant_view(self)
        except ValueError as e:
            frappe.throw(_(str(e)))
        if view["is_template"]:
            errors = variants.validate_template(view)
        elif view["variant_of"]:
            tmpl_name = frappe.db.get_value(
                self.doctype, {"part_number": view["variant_of"], "state": "Released"}, "name")
            template = rrec.variant_view(frappe.get_doc(self.doctype, tmpl_name)) if tmpl_name else None
            siblings = [rrec.variant_view(row) for row in frappe.get_all(
                self.doctype, filters={"variant_of": view["variant_of"], "state": ["!=", "Cancelled"]},
                fields=["name", "part_number", "attribute_values"])]
            errors = variants.validate_variant(view, template, siblings)
        else:
            errors = []
        if errors:
            frappe.throw("<br>".join(_(e) for e in errors), title=_("Invalid variant setup"))

    def _guard(self, before):
        # Restored, not refused: a form left open while a sync ran holds old values.
        for field in SYNC_FIELDS:
            self.set(field, before.get(field))
        for field in rev.changed_fields(before, self, SYSTEM_FIELDS):
            frappe.throw(_("{0} cannot be edited directly.").format(self.meta.get_label(field)))
        if before.stock_uom != self.stock_uom and self.erpnext_item:
            frappe.throw(_("Unit of measure is locked after the first sync to ERPNext."))
        # Asked for while the engineer can still add it, not only at the release.
        if (before.state, self.state) == ("Draft", "In Review") and release_guard(self):
            frappe.throw(release_guard(self))
        if before.state != self.state:
            approvals.refuse_alone("item_revision_to", self.name, self.state)
        changed = rev.changed_fields(before, self, [
            f.fieldname for f in self.meta.fields
            if f.fieldtype not in ("Table", "Section Break", "Column Break")
            # before_save validates the transition itself.
            and f.fieldname not in SYNC_FIELDS + ("state",)])
        links_changed = _document_links(before) != _document_links(self)
        if rev.is_editable(before.state):
            # The release refuses a part without a group, so an empty one may still be filled in.
            if links_changed or [f for f in changed if f != "item_group" or before.get("item_group")]:
                approvals.refuse_edit("item_revision_to", self.name)
        else:
            if before.state == "Released" and rev.MANAGER_ROLES & set(frappe.get_roles()):
                # A released part still moves on to Service and End of Life. An empty group
                # may be filled in, because the sync to ERPNext fails without one.
                allowed = {"lifecycle_phase"} | (set() if before.get("item_group") else {"item_group"})
                changed = [field for field in changed if field not in allowed]
            if changed or links_changed:
                frappe.throw(_("A {0} revision is read-only. Create a new revision through an ECO.")
                             .format(before.state))

    def on_update(self):
        before = self.get_doc_before_save()
        old_state = before.state if before else None
        if old_state and old_state != self.state and self.state == "Released":
            self._on_release()
        elif old_state and old_state != self.state and self.state == "Cancelled":
            bom_data.cancel_open_boms(self.name)

    def _on_release(self):
        siblings = frappe.get_all(self.doctype, filters={"part_number": self.part_number},
                                  fields=["name", "state"], as_list=True)
        for name in rev.released_to_obsolete(siblings, self.name):
            frappe.db.set_value(self.doctype, name, "state", "Obsolete", update_modified=True)
            extensions.state_written(self.doctype, name, "Released", "Obsolete")
        self.db_set("released_on", now_datetime(), update_modified=False)
        bom_data.retire_replaced_boms(self.name)

    def on_trash(self):
        if self.state != "Draft" or self.previous_revision:
            frappe.throw(_("Only a first Draft revision can be deleted; cancel it instead."))

    def before_save(self):
        # Workflow transitions set the state field before validate runs.
        before = self.get_doc_before_save()
        if before and before.state != self.state:
            try:
                rev.check_transition(before.state, self.state)
            except ValueError as e:
                frappe.throw(_(str(e)))


def release_guard(doc):
    """``plm_release_guards``: ERPNext refuses an Item without an Item Group."""
    if doc.doctype != "PLM Item Revision" or doc.get("item_group"):
        return None
    return _("{0}: choose an Item Group first. ERPNext cannot create the Item without it.").format(doc.name)


def _document_links(doc):
    """Linked documents and their usage, ignoring row order and fetched columns."""
    return sorted((row.document, row.usage or "") for row in doc.get("documents") or [])


def _next_label(existing, scheme):
    with readable_refusals():
        return rev.next_revision(rev.latest_revision(existing), scheme or "alpha")


@frappe.whitelist(methods=["POST"])
def new_revision(source):
    """Create the next Draft revision from a Released one and return its name."""
    require_names(source)
    src = frappe.get_doc("PLM Item Revision", source)
    src.check_permission("read")
    frappe.has_permission("PLM Item Revision", "create", throw=True)
    siblings = frappe.get_all("PLM Item Revision", filters={"part_number": src.part_number},
                              pluck="state")
    ok, message = rdiff.can_start_new_revision(src.state, siblings)
    if not ok:
        frappe.throw(_(message))
    doc = frappe.new_doc("PLM Item Revision")
    for field in ("part_number", "title", "description", "item_group", "stock_uom", "revision_scheme",
                  "is_template", "variant_of", "attributes", "attribute_values", "part_class",
                  "lifecycle_phase", "source_type", "company", "mass_kg",
                  "material_spec", "finish", "metadata_json"):
        doc.set(field, src.get(field))
    existing = frappe.get_all("PLM Item Revision", filters={"part_number": src.part_number},
                              pluck="revision")
    doc.revision = _next_label(existing, src.revision_scheme)
    doc.class_attributes = part_classes.carried_values(src)
    doc.previous_revision = src.name
    linked = set()
    for row in src.documents:
        document = _current_document(row.document)
        if document not in linked:
            linked.add(document)
            doc.append("documents", {"document": document, "usage": row.usage})
    doc.flags.plm_internal = True
    doc.insert()
    return doc.name


def _current_document(name):
    """The furthest Released successor of a controlled document, or the document itself."""
    current, older, seen = name, [name], {name}
    while older:
        newer = [r for r in frappe.get_all(
            "PLM Document", filters={"supersedes": ["in", older]}, fields=["name", "state"])
            if r["name"] not in seen]
        older = [r["name"] for r in newer]
        seen.update(older)
        current = next((r["name"] for r in newer if r["state"] == "Released"), current)
    return current


@frappe.whitelist()
def get_revision_history(part_number):
    """Revisions of a part, newest first (only those the caller may read)."""
    require_names(part_number)
    rows = frappe.get_list(
        "PLM Item Revision", filters={"part_number": part_number},
        fields=["name", "revision", "title", "state", "released_on", "eco", "previous_revision"])
    return rdiff.order_history(rows)


@frappe.whitelist()
def compare_revisions(old, new):
    """Field and document-link differences between two revisions of one part."""
    require_names(old, new)
    a = frappe.get_doc("PLM Item Revision", old)
    b = frappe.get_doc("PLM Item Revision", new)
    a.check_permission("read")
    b.check_permission("read")
    if a.part_number != b.part_number:
        frappe.throw(_("Revisions must belong to the same part."))
    links = lambda d: [{"document": r.document, "usage": r.usage} for r in d.documents]  # noqa: E731
    return {
        "fields": rdiff.diff_records(a.as_dict(), b.as_dict()),
        "documents": rdiff.diff_document_links(links(a), links(b)),
    }
