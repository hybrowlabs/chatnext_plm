# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Extension points other apps fill from their own ``hooks.py``.

Every hook is a list of dotted paths, except ``plm_cad_parsers`` which maps a
file extension to one. This app only looks the paths up; it never imports an
add-in by name. Signatures are described in docs/13-extension-hooks.md.
"""

from html import escape

import frappe
from frappe import _

from chatnext_plm.api.guard import require_names

REVISION = "PLM Item Revision"
BOM = "PLM BOM"
DOCUMENT = "PLM Document"
ECO = "PLM ECO"
DOCTYPES = (REVISION, BOM, DOCUMENT, ECO)
WEBHOOK_JOB = "chatnext_plm.extensions.deliver_webhook_event"


def handlers(hook):
    return [frappe.get_attr(path) for path in frappe.get_hooks(hook) or []]


def _refuse(hook, title, *args):
    """Run every handler and refuse with all the reasons they return."""
    problems = []
    for handler in handlers(hook):
        found = handler(*args)
        if found:
            problems += [found] if isinstance(found, str) else list(found)
    if problems:
        frappe.throw("<br>".join(escape(str(p)) for p in problems), title=title)


def validate_document(doc, method=None):
    """doc_events ``validate``: BOM validators, approval gates and release guards."""
    before = doc.get_doc_before_save()
    if doc.doctype == BOM:
        _refuse("plm_bom_validators", _("BOM check failed"), doc)
    if doc.doctype == ECO and before and _newly_approved(before, doc):
        _refuse("plm_approval_gates", _("Cannot approve"), doc, frappe.session.user)
    if before and before.get("state") != "Released" and doc.get("state") == "Released":
        _refuse("plm_release_guards", _("Cannot release"), doc)


def guard_release(doctype, name):
    """Release guards for a record whose state is about to be written directly."""
    if frappe.get_hooks("plm_release_guards"):
        _refuse("plm_release_guards", _("Cannot release"), frappe.get_doc(doctype, name))


def _newly_approved(before, doc):
    old = [row.get("decision") for row in before.get("approvals") or []]
    new = [row.get("decision") for row in doc.get("approvals") or []]
    return any(n == "Approved" and o != "Approved" for o, n in zip(old, new))


def on_update(doc, method=None):
    """doc_events ``on_update``: announce a saved state change."""
    if frappe.flags.get("plm_adopting"):
        return
    before = doc.get_doc_before_save()
    state_changed(doc.doctype, doc.name, before.get("state") if before else None, doc.get("state"))


def state_written(doctype, name, old_state, new_state):
    """For a state written directly: no Version row is made, so the timeline is told here."""
    if old_state != new_state:
        frappe.get_doc(doctype, name).add_comment(
            "Info", _("State changed from {0} to {1}.").format(_(old_state), _(new_state)))
    state_changed(doctype, name, old_state, new_state)


def state_changed(doctype, name, old_state, new_state):
    """Tell other apps. A direct write goes through state_written."""
    if old_state == new_state:
        return
    for handler in handlers("plm_lifecycle_events"):
        handler(doctype, name, old_state, new_state)
    payload = {"doctype": doctype, "name": name, "from_state": old_state,
               "to_state": new_state, "user": frappe.session.user}
    for path in frappe.get_hooks("plm_webhook_events") or []:
        frappe.enqueue(WEBHOOK_JOB, handler=path, payload=payload, enqueue_after_commit=True)


def deliver_webhook_event(handler, payload):
    """Background job. Not whitelisted. Sending anything anywhere is the handler's job."""
    if handler in (frappe.get_hooks("plm_webhook_events") or []):
        frappe.get_attr(handler)(payload)


def impact_sections(eco):
    """Extra blocks of an ECO's impact summary: ``{"title": str, "lines": [str]}``."""
    sections = []
    for handler in handlers("plm_impact_providers"):
        found = handler(eco)
        if found:
            sections.append({"title": str(found["title"]),
                             "lines": [str(line) for line in found.get("lines") or []]})
    return sections


def after_sync(doctype, name, target):
    for handler in handlers("plm_sync_extensions"):
        handler(doctype, name, target)


def transform_download(document, filename, content):
    """Pass a controlled file through each transformer before this app serves it."""
    for handler in handlers("plm_document_download_transformers"):
        content = handler(document, filename, content)
    return content


def goes_on_item(document, item):
    """False when any filter keeps the document's file off the ERPNext Item."""
    filters = handlers("plm_item_file_filters")
    if not filters:
        return True
    doc = frappe.get_doc(DOCUMENT, document)
    return all(handler(doc, item) is not False for handler in filters)


def cad_parsers():
    """``{extension: parser}`` for the formats added by other apps."""
    hooked = frappe.get_hooks("plm_cad_parsers") or {}
    return {ext.lower(): frappe.get_attr(paths[-1]) for ext, paths in hooked.items()}


def extend_bootinfo(bootinfo):
    bootinfo.plm_cad_extensions = sorted(
        ext.lower() for ext in frappe.get_hooks("plm_cad_parsers") or {})


def allows(doc, ptype, user):
    """False when any attribute check refuses. A check can only take access away."""
    return all(handler(doc, ptype, user) is not False for handler in handlers("plm_abac_checks"))


def _sections(hook, doc):
    sections = []
    for handler in handlers(hook):
        found = handler(doc)
        if found:
            sections.append({"title": str(found["title"]),
                             "rows": [[str(label), "" if value is None else str(value)]
                                      for label, value in found.get("rows") or []]})
    return sections


def _readable(doctype, name):
    if doctype not in DOCTYPES:
        frappe.throw(_("Not a PLM record"))
    require_names(name)
    doc = frappe.get_doc(doctype, name)
    doc.check_permission("read")
    return doc


@frappe.whitelist()
def get_form_sections(doctype, name):
    """Read-only blocks other apps add to a PLM form."""
    return _sections("plm_form_sections", _readable(doctype, name))


@frappe.whitelist()
def get_ai_context(doctype, name):
    """What other apps tell an assistant about a record the caller may read."""
    return _sections("plm_ai_context_providers", _readable(doctype, name))
