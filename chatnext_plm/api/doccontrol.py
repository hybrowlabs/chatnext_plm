# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
import frappe

from chatnext_plm.api import common, supplier
from chatnext_plm.api.guard import now, require_names, require_roles, today_date
from chatnext_plm.chatnext_plm.notifications import active_suppliers, tell_holder
from chatnext_plm.logic import open_work, persona

ROLES = ("PLM Document Controller",)
STALE_DAYS = 7
TO_RELEASE_SHOWN = 100
UNLINKED_SHOWN = 50
TO_RELEASE = {"state": "Draft", "version": [">", 0], "checked_out_by": ["is", "not set"]}


def _held():
    return frappe.get_list("PLM Document", filters={"checked_out_by": ["is", "set"]},
                           fields=["name", "title", "checked_out_by", "checked_out_on"])


@frappe.whitelist()
def get_checkouts():
    require_roles(*ROLES)
    rows = persona.aging(_held(), now(), 0, since_field="checked_out_on")
    names = common._full_names([row["checked_out_by"] for row in rows])
    for row in rows:
        row["holder"] = names.get(row["checked_out_by"]) or row["checked_out_by"]
    return rows


@frappe.whitelist()
def get_unlinked_documents():
    """Current documents that no part revision links to, most recently changed first."""
    require_roles(*ROLES)
    linked = set(frappe.get_all("PLM Document Link", filters={"parenttype": "PLM Item Revision"},
                                pluck="document"))
    current = frappe.get_list("PLM Document", filters={"state": ["!=", "Obsolete"]},
                              pluck="name", order_by="modified desc", limit_page_length=0)
    unlinked = [name for name in current if name not in linked][:UNLINKED_SHOWN]
    return frappe.get_list("PLM Document", filters={"name": ["in", unlinked or [""]]},
                           fields=["name", "title", "doc_type", "state"], order_by="modified desc")


@frappe.whitelist(methods=["POST"])
def force_release_lock(document):
    """Clear a check-out held by someone else (audited through track_changes)."""
    require_roles(*ROLES)
    require_names(document)
    doc = frappe.get_doc("PLM Document", document)
    doc.check_permission("write")
    if not doc.checked_out_by:
        frappe.throw(frappe._("Document is not checked out"))
    holder = doc.checked_out_by
    doc.add_comment("Info", "Check-out by %s released by document controller" % holder)
    doc.checked_out_by = None
    doc.checked_out_on = None
    doc.flags.plm_internal = True
    doc.save()
    tell_holder(doc.name, doc.title, holder)
    return {"document": document}


@frappe.whitelist()
def card_stale_checkouts(filters=None):
    require_roles(*ROLES)
    # 0 or unset turns the reminders off; the card still needs a threshold to count by.
    days = frappe.db.get_single_value("PLM Settings", "stale_checkout_days") or STALE_DAYS
    return {"value": len(persona.stale_checkouts(_held(), now(), days)), "fieldtype": "Int"}


@frappe.whitelist()
def card_documents_to_release(filters=None):
    """How many documents wait for release, also those the list leaves out."""
    require_roles(*ROLES)
    waiting = frappe.get_list("PLM Document", filters=TO_RELEASE, pluck="name", limit_page_length=0)
    return {"value": len(waiting), "fieldtype": "Int"}


@frappe.whitelist()
def get_documents_to_release():
    """Drafts with a checked-in version that nobody holds: the 100 longest untouched ones."""
    require_roles(*ROLES)
    documents = frappe.get_list(
        "PLM Document", filters=TO_RELEASE,
        fields=["name", "title", "doc_type", "state", "version", "file", "modified"],
        order_by="modified asc", limit=TO_RELEASE_SHOWN)
    names = [d["name"] for d in documents]
    parts, versions = _parts_of(names), _versions_of(names)
    people = common._full_names([v["checked_in_by"] for v in versions.values() if v["checked_in_by"]])
    for document in documents:
        current = versions.get((document["name"], document["version"]), {})
        document["part"] = parts.get(document["name"], "")
        user = current.get("checked_in_by")
        document["checked_in_by"] = people.get(user) or user
    return documents


def _parts_of(documents):
    """{document: "PN rev A, ..."} naming the part revisions that link each document."""
    links = frappe.get_all(
        "PLM Document Link",
        filters={"parenttype": "PLM Item Revision", "document": ["in", documents]},
        fields=["parent", "document"])
    labels = {r["name"]: "%s rev %s" % (r["part_number"], r["revision"])
              for r in _revisions({"name": ["in", [link["parent"] for link in links]]})}
    parts = {}
    for link in links:
        if link["parent"] in labels:
            parts.setdefault(link["document"], []).append(labels[link["parent"]])
    return {document: ", ".join(sorted(found)) for document, found in parts.items()}


def _versions_of(documents):
    """{(document, version): checked-in version row}."""
    rows = frappe.get_all(
        "PLM Document Version",
        filters={"parenttype": "PLM Document", "parent": ["in", documents]},
        fields=["parent", "version", "checked_in_by", "checked_in_on", "file_size_bytes"])
    return {(r["parent"], r["version"]): r for r in rows}


def _full_name(user):
    return user and (frappe.db.get_value("User", user, "full_name") or user)


@frappe.whitelist()
def get_release_document(document):
    """What the controller reads before releasing one document."""
    require_roles(*ROLES)
    require_names(document)
    doc = frappe.get_doc("PLM Document", document)
    doc.check_permission("read")
    current = _versions_of([doc.name]).get((doc.name, doc.version), {})
    return {
        "document": doc.name, "title": doc.title, "doc_type": doc.doc_type, "state": doc.state,
        "version": doc.version, "file": doc.file,
        "file_name": (doc.file or "").rsplit("/", 1)[-1],
        "size_bytes": current.get("file_size_bytes"),
        "checked_in_by": _full_name(current.get("checked_in_by")),
        "checked_in_on": current.get("checked_in_on"),
        "external_visible": doc.external_visible,
        "part": _parts_of([doc.name]).get(doc.name, ""),
    }


@frappe.whitelist()
def search_released_parts(text="", chosen=None):
    """What can be shared: the latest released matches, after the part already chosen."""
    require_roles(*ROLES)
    return _part_options("Released", "released_on desc", text, chosen)


@frappe.whitelist()
def search_draft_parts(text="", chosen=None):
    """What a document can be linked to: Draft revisions, the last changed first."""
    require_roles(*ROLES)
    return _part_options("Draft", "modified desc", text, chosen)


def _part_options(state, order_by, text, chosen):
    require_names(*filter(None, (text, chosen)))
    like = ["like", "%" + (text or "").strip() + "%"]
    fields = ["name", "part_number", "revision", "title"]
    found = frappe.get_list(
        "PLM Item Revision", filters={"state": state},
        or_filters={"part_number": like, "title": like}, fields=fields,
        order_by=order_by, limit=20)
    # The picker shows a bare document name for a value that is not among its options.
    if chosen and chosen not in [p["name"] for p in found]:
        found = frappe.get_list("PLM Item Revision", filters={"name": chosen, "state": state},
                                fields=fields) + found
    return [{"label": "%s rev %s · %s" % (p["part_number"], p["revision"], p["title"]),
             "value": p["name"]} for p in found]


@frappe.whitelist()
def get_share_options():
    """Who a part can be shared with: enabled supplier users."""
    require_roles(*ROLES)
    # get_all: PLM roles have no User permission. Sharing needs the address of a supplier.
    holders = frappe.get_all("Has Role", filters={"role": "PLM Supplier", "parenttype": "User"},
                             pluck="parent")
    users = frappe.get_all("User", filters={"name": ["in", holders or [""]], "enabled": 1},
                           fields=["name", "full_name"], order_by="full_name")
    return {
        "suppliers": [{"label": "%s (%s)" % (u["full_name"] or u["name"], u["name"]),
                       "value": u["name"]} for u in users],
    }


@frappe.whitelist()
def get_share_preview(item_revision=None):
    """What a supplier would receive for a Released revision, and who already has it."""
    require_roles(*ROLES)
    if not item_revision:
        return None
    require_names(item_revision)
    found = _revisions({"name": item_revision, "state": "Released"})
    if not found:
        frappe.throw(frappe._("Only a Released revision can be shared"))
    part = found[0]
    return {
        "item_revision": part["name"], "part_number": part["part_number"],
        "revision": part["revision"], "title": part["title"],
        "documents": [{"document": d["name"], "title": d["title"], "version": d["version"],
                       "file_name": (d["file"] or "").rsplit("/", 1)[-1]}
                      for d in supplier._visible_documents(part["name"])],
        "has_file": bool(supplier._with_file([part["name"]])),
        "shared_with": sorted(frappe.get_list(
            "PLM Supplier Share", filters={"item_revision": part["name"]}, pluck="user")),
    }


def _revisions(filters):
    return frappe.get_list(
        "PLM Item Revision", filters=filters,
        fields=["name", "part_number", "revision", "title", "state", "released_on"],
        limit_page_length=0)


def _with_names(shares):
    """The shares, each with its supplier's full name, or the address without one."""
    names = {u["name"]: u.get("full_name") for u in frappe.get_all(
        "User", filters={"name": ["in", sorted({s["user"] for s in shares}) or [""]]},
        fields=["name", "full_name"])}
    return [dict(s, supplier=names.get(s["user"]) or s["user"]) for s in shares]


def _shares():
    return frappe.get_list(
        "PLM Supplier Share",
        fields=["name", "user", "item_revision", "shared_on", "acknowledged", "acknowledged_on"],
        order_by="shared_on desc", limit_page_length=0)


@frappe.whitelist()
def get_shares():
    """Every share with its part and how far the supplier is with it."""
    require_roles(*ROLES)
    shares = _with_names(_shares())
    parts = {r["name"]: r for r in _revisions(
        {"name": ["in", [s["item_revision"] for s in shares]]})}
    with_file = supplier._with_file(sorted(parts))
    today = today_date()
    return [dict(s, status=open_work.share_status(s, parts[s["item_revision"]], with_file),
                 shared=persona.short_date(s.get("shared_on"), today),
                 **{f: parts[s["item_revision"]].get(f)
                    for f in ("part_number", "revision", "title", "state")})
            for s in shares if s["item_revision"] in parts]


@frappe.whitelist()
def get_outdated_shares():
    """Suppliers who have a replaced revision and not yet the current one."""
    require_roles(*ROLES)
    active = active_suppliers()
    shares = [s for s in _shares() if s["user"] in active]
    numbers = [r["part_number"] for r in _revisions(
        {"name": ["in", [s["item_revision"] for s in shares]]})]
    rows = open_work.outdated_share_rows(shares, _revisions({"part_number": ["in", numbers]}))
    with_file = supplier._with_file(sorted({r["current_revision"] for r in rows}))
    return [dict(r, row="%s %s" % (r["user"], r["part_number"]),
                 has_file=r["current_revision"] in with_file) for r in _with_names(rows)]


@frappe.whitelist(methods=["POST"])
def release(document):
    """Release a Draft document; the controller checks permission, versions and check-out."""
    require_roles(*ROLES)
    require_names(document)
    frappe.get_doc("PLM Document", document).release()
    return {"document": document}


@frappe.whitelist(methods=["POST"])
def link_document(document, item_revision, usage="Reference"):
    """Link a document to a Draft revision, and nothing else on that revision.

    The role only reads part revisions, so the save skips the write permission after the checks
    here. The revision's own validation still runs.
    """
    require_roles(*ROLES)
    require_names(document, item_revision)
    doc = frappe.get_doc("PLM Document", document)
    doc.check_permission("write")
    revision = frappe.get_doc("PLM Item Revision", item_revision)
    revision.check_permission("read")
    if doc.state == "Obsolete":
        frappe.throw(frappe._("An Obsolete document cannot be linked"))
    if revision.state != "Draft":
        frappe.throw(frappe._("Documents can only be added to a Draft revision."))
    if document in [row.document for row in revision.get("documents") or []]:
        frappe.throw(frappe._("The document is already linked to this revision"))
    revision.append("documents", {"document": document, "usage": usage})
    revision.flags.ignore_permissions = True
    revision.save()
    revision.add_comment("Info", "Document %s linked by document controller" % document)
    return {"item_revision": item_revision}


@frappe.whitelist(methods=["POST"])
def share(item_revision, user, notes=None):
    """Give a supplier a Released revision. Inserting checks create permission and the rest."""
    require_roles(*ROLES)
    require_names(item_revision, *filter(None, [user]))
    if frappe.db.get_value("PLM Item Revision", item_revision, "state") != "Released":
        frappe.throw(frappe._("Only a Released revision can be shared"))
    doc = frappe.new_doc("PLM Supplier Share")
    doc.update({"item_revision": item_revision, "user": user, "notes": notes})
    doc.insert()
    return {"share": doc.name}
