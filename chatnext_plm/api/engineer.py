# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
import frappe
from frappe import _

from chatnext_plm.api.guard import (SUPERVISORS, json_list, json_object, named, plain_text, require_names, require_roles,
                                    session_user, with_release_dates, today_date)
from chatnext_plm.chatnext_plm import approvals, bom_data, notifications, part_classes, practice
from chatnext_plm.logic import bom_types
from chatnext_plm.logic import impact as impact_logic
from chatnext_plm.logic import bom as bom_logic
from chatnext_plm.logic import eco_logic, next_step, persona, revision_diff
from chatnext_plm.logic import revision as revision_logic

ROLES = ("PLM Engineer",)
# The part page is shared; what each of them sees is up to the document permissions.
READERS = persona.PART_READERS
UNFINISHED = tuple(s for s in eco_logic.STATES
                   if s not in (eco_logic.RELEASED, eco_logic.CANCELLED))
# What an engineer types on a part; everything else is set by the server.
PART_FIELDS = ("title", "description", "item_group", "stock_uom", "part_class", "class_attributes",
               "lifecycle_phase", "iteration", "source_type", "company", "mass_kg", "material_spec",
               "finish", "metadata_json")
# What the page can show in one table without slowing the browser down.
MAX_LEVEL_ROWS = 500
NEW_PART_FIELDS = ("part_number", "revision_scheme")


@frappe.whitelist()
def get_workbench():
    """Counts and queues of the caller's own work."""
    require_roles(*ROLES)
    user = session_user()
    drafts = frappe.get_list(
        "PLM Item Revision", filters={"owner": user, "state": "Draft"},
        fields=["name", "part_number", "revision", "title", "state", "source_type", "modified"],
        order_by="modified desc", limit=50)
    ecos = frappe.get_list(
        "PLM ECO", filters={"requested_by": user, "state": ["in", list(UNFINISHED)]},
        fields=["name", "title", "state", "modified"], order_by="modified desc", limit=50)
    docs = _checked_out_by_me()
    _add_next_steps(drafts, docs)
    for eco in ecos:
        if eco["state"] == eco_logic.REJECTED:
            eco["rejection"] = _rejection(approvals.of_change(eco["name"]))
    return {"drafts": drafts, "ecos": ecos, "checked_out": docs}


def _checked_out_by_me():
    return frappe.get_list(
        "PLM Document", filters={"checked_out_by": session_user()},
        fields=["name", "title", "version"], limit=50)


def _next_step(doc):
    """What a Draft revision is waiting on, the same answer as on the home page."""
    draft = {"name": doc.name, "source_type": doc.source_type}
    _add_next_steps([draft], _checked_out_by_me())
    return draft["waiting_on"]


def _add_next_steps(drafts, checked_out):
    """Set ``waiting_on`` on each draft, reading all drafts at once."""
    names = [d["name"] for d in drafts] or [""]
    titles = {d["name"]: d["title"] for d in checked_out}
    held = {r["parent"]: titles[r["document"]] for r in frappe.get_all(
        "PLM Document Link", fields=["parent", "document"],
        filters={"parent": ["in", names], "parenttype": "PLM Item Revision"})
        if r["document"] in titles}
    with_bom = None
    if frappe.has_permission("PLM BOM", "read"):
        with_bom = set(frappe.get_list(
            "PLM BOM", pluck="item_revision", limit_page_length=0,
            filters={"item_revision": ["in", names], "state": ["!=", "Cancelled"]}))
    changes = _open_changes(names)
    for draft in drafts:
        needs_bom = (with_bom is not None and draft["name"] not in with_bom
                     and draft.get("source_type") not in ("Buy", "Customer Supplied"))
        draft["waiting_on"] = next_step.waiting_on(
            changes.get(draft["name"]), held.get(draft["name"]), needs_bom)


def _read(doctype, name):
    require_names(name)
    doc = frappe.get_doc(doctype, name)
    doc.check_permission("read")
    return doc


def _bom_of(item_revision, like=None):
    """Name of the revision's BOM, if the caller may see one.

    Of the type and plant of ``like`` when given, else the preferred one.
    """
    if not (item_revision and frappe.has_permission("PLM BOM", "read")):
        return None
    boms = frappe.get_list(
        "PLM BOM", filters={"item_revision": item_revision, "state": ["!=", "Cancelled"]},
        fields=["name", "bom_type", "plant"])
    if like:
        boms = [b for b in boms if bom_types.key(b) == bom_types.key(like)]
    found = bom_types.preferred(boms)
    return found["name"] if found else None


def _where_used(name):
    """Assemblies holding this revision, direct or not; None without BOM access."""
    if not frappe.has_permission("PLM BOM", "read"):
        return None
    structure = bom_data.structure_above(name, bom_data.readable(bom_data.ACTIVE_STATES))
    rows = bom_logic.assemblies_above(structure, name)
    parents = {p["name"]: p for p in frappe.get_list(
        "PLM Item Revision", filters={"name": ["in", [r["parent"] for r in rows] or [""]]},
        fields=["name", "title", "state"], limit_page_length=0)}
    return [{"parent": r["parent"], "title": parents[r["parent"]]["title"],
             "state": parents[r["parent"]]["state"], "level": r["level"]}
            for r in rows if r["parent"] in parents]


def _matching(text):
    like = ["like", "%" + plain_text(text) + "%"]
    return {"part_number": like, "title": like} if text else None


@frappe.whitelist()
def search_parts(text=""):
    """Every revision the caller may read, drafts included."""
    require_roles(*READERS)
    return with_release_dates(frappe.get_list(
        "PLM Item Revision", or_filters=_matching(text),
        fields=["name", "part_number", "revision", "title", "state", "stock_uom", "released_on"],
        order_by="modified desc", limit=50))


@frappe.whitelist()
def get_new_part_options():
    """Choices of the new part form."""
    require_roles(*ROLES)
    # get_all: PLM roles have no permission on these setup lists, and only names are read.
    return {"units": frappe.get_all("UOM", filters={"enabled": 1}, pluck="name", order_by="name"),
            "item_groups": frappe.get_all(
                "Item Group", filters={"is_group": 0}, pluck="name", order_by="name"),
            "classes": frappe.get_list(
                "PLM Part Class", pluck="name", order_by="name", limit_page_length=0)}


@frappe.whitelist()
def get_class_attributes(part_class):
    """What a part of this class can be given, its own and inherited attributes."""
    require_roles(*ROLES)
    require_names(part_class)
    _read("PLM Part Class", part_class)
    return part_classes.schema_of(part_class)


@frappe.whitelist()
def get_part(name):
    """One revision with its documents, BOM, history and where it is used."""
    require_roles(*READERS)
    doc = _read("PLM Item Revision", name)
    documents = _documents_of(doc)
    history = frappe.get_list(
        "PLM Item Revision", filters={"part_number": doc.part_number},
        fields=["name", "revision", "title", "state", "released_on", "eco", "previous_revision"])
    part = {k: doc.get(k) for k in ("name", "part_number", "revision", "state", "previous_revision",
                                    "eco", "released_on", "revision_scheme", "is_sample", *PART_FIELDS)}
    part["modified"] = str(doc.modified)
    part["description_text"] = persona.plain_text(part["description"])
    drafting = doc.state == "Draft" and bool(set(ROLES) & set(frappe.get_roles()))
    # Its pages also offer to edit the part, its BOM and its documents on this.
    can_raise = drafting and not approvals.change_awaiting_release("item_revision_to", doc.name)
    return {"part": part, "can_raise_change": can_raise,
            "next_step": _next_step(doc) if drafting else None,
            "is_engineer": bool(set(ROLES) & set(frappe.get_roles())), "documents": documents, "bom": _bom_of(name), "where_used": _where_used(name),
            "history": with_release_dates(revision_diff.order_history(history)),
            "actions": _part_actions(doc), "own_release": _own_release(doc),
            "can_revise": _can_revise(doc, history)}


def _part_steps(doc):
    """(action, whether the caller may take it) for the workflow steps open to their role."""
    if not persona.has_any_role(frappe.get_roles(), ROLES + SUPERVISORS):
        return []
    from frappe.model.workflow import get_transitions, has_approval_access

    # get_transitions checks the role only; a creator may not release their own part.
    return [(t["action"], has_approval_access(session_user(), doc, t)) for t in get_transitions(doc)]


def _part_actions(doc):
    """Workflow actions on this revision that the caller may take."""
    actions = dict.fromkeys(action for action, allowed in _part_steps(doc) if allowed)
    if approvals.change_awaiting_release("item_revision_to", doc.name):
        return [action for action in actions if action not in ("Release", "Cancel")]
    return list(actions)


def _own_release(doc):
    """Whether only having created the part keeps the caller from releasing it."""
    release = [allowed for action, allowed in _part_steps(doc) if action == "Release"]
    # A part on an open change is released with that change.
    return bool(release) and not any(release) and not _open_change(doc.name)


def _can_revise(doc, history):
    allowed, _reason = revision_diff.can_start_new_revision(doc.state, [r["state"] for r in history])
    return bool(allowed and persona.has_any_role(frappe.get_roles(), ROLES + SUPERVISORS)
                and frappe.has_permission("PLM Item Revision", "create"))


@frappe.whitelist(methods=["POST"])
def apply_part_action(name, action):
    """Move a revision along its workflow, which decides who may do what."""
    require_roles(*ROLES)
    require_names(name, action)
    from frappe.model.workflow import apply_workflow

    apply_workflow(frappe.get_doc("PLM Item Revision", name), action)


@frappe.whitelist(methods=["POST"])
def save_part(values, name=None, modified=None):
    """Create a part (no name) or edit a revision; the controller decides what may change.

    ``modified`` is the stamp of the revision the values were read from; a save over a
    revision that has changed since is refused.
    """
    require_roles(*ROLES)
    values = json_object(values)
    if named(name):
        doc = frappe.get_doc("PLM Item Revision", name)
        doc.check_permission("write")
        if modified is not None and modified != str(doc.modified):
            frappe.throw(_("The part has changed since you opened it. Reload the page and try again."))
        allowed = PART_FIELDS
    else:
        doc = frappe.new_doc("PLM Item Revision")
        allowed = PART_FIELDS + NEW_PART_FIELDS
    for field in allowed:
        if field in values:
            doc.set(field, values[field])
    if values.get("class_attributes") == "":
        doc.class_attributes = None  # the JSON column refuses ""
    doc.save() if name else doc.insert()
    return doc.name


@frappe.whitelist()
def get_bom(item_revision):
    """The revision's BOM lines, and what differs from the previous revision's BOM."""
    require_roles(*READERS)
    revision = _read("PLM Item Revision", item_revision)
    name = _bom_of(item_revision)
    bom = _read("PLM BOM", name) if name else None
    lines = [{f: row.get(f) for f in bom_logic.LINE_FIELDS} for row in (bom.lines if bom else [])]
    titles = bom_data.component_titles(lines)
    for line in lines:
        line["title"] = titles.get(bom_logic.label(line))
    previous = _bom_of(revision.get("previous_revision"), bom)
    changes, compared, removed, previous_revision = [], {}, [], None
    if name and previous:
        old_lines, new_lines = bom_data.lines_of(previous), bom_data.lines_of(name)
        changes = bom_logic.describe_diff(bom_logic.diff_lines(old_lines, new_lines))
        compared = bom_logic.compared(old_lines, new_lines)
        gone = [row for row in _read("PLM BOM", previous).lines if bom_logic.compared_line(compared, row) == "Removed"]
        names = bom_data.component_titles(gone)
        removed = list(dict.fromkeys(names.get(bom_logic.label(row)) or row.component for row in gone))
        previous_revision = frappe.db.get_value("PLM Item Revision", revision.previous_revision, "revision")
    for line in lines:
        line["compared"] = bom_logic.compared_line(compared, line)
    left_behind = bool(bom) and revision_logic.left_behind(
        revision.state, bom.state, _open_change(item_revision))
    actions = _bom_actions(bom) if left_behind else []
    if revision.state != "Released" and "Release" in actions:
        actions.remove("Release")  # ERPNext has no Item yet to give the BOM to
    return {"name": name, "state": bom.state if bom else None, "quantity": bom.quantity if bom else 1,
            "bom_type": bom.bom_type if bom else None, "lines": lines,
            "is_sample": bom.get("is_sample") if bom else 0,
            "previous": previous, "changes": changes,
            "previous_revision": previous_revision, "removed": removed,
            "modified": str(bom.modified) if bom else "", "left_behind": left_behind,
            "deeper": bom_data.has_sub_boms(lines),
            "actions": actions}


def _bom_actions(bom):
    if not frappe.has_permission("PLM BOM", "write", bom.name):
        return []
    return revision_logic.bom_actions(bom.state, frappe.get_roles())


@frappe.whitelist(methods=["POST"])
def apply_bom_action(name, action):
    """Submit, return or release a BOM whose revision went ahead without it."""
    require_roles(*ROLES)
    require_names(name, action)
    doc = frappe.get_doc("PLM BOM", name)
    doc.check_permission("write")
    if action not in _bom_actions(doc):
        frappe.throw(_("{0} is {1}. You cannot do this now: {2}").format(name, _(doc.state), _(action)))
    doc.state = revision_logic.BOM_ACTIONS[action]
    doc.save()


@frappe.whitelist()
def get_bom_levels(item_revision=""):
    """Every level of the revision's BOM, with total quantities for one unit; none if left out.

    Where the list would be too long, `note` says at which level it stops.
    """
    require_roles(*READERS)
    if not named(item_revision):
        return {"rows": [], "note": ""}
    _read("PLM Item Revision", item_revision)
    name = _bom_of(item_revision)
    rows, note = bom_data.explode(_read("PLM BOM", name), MAX_LEVEL_ROWS) if name else ([], "")
    titles = bom_data.component_titles(rows)
    return {"note": note, "rows": [
        dict(row, key=str(i), title=titles.get(bom_logic.label(row)), qty=round(row["qty"], 6))
        for i, row in enumerate(rows)]}


@frappe.whitelist()
def get_compare(item_revision):
    """The BOM of a revision against the previous revision's, with the files of both."""
    require_roles(*READERS)
    revision = _read("PLM Item Revision", item_revision)
    before = revision.get("previous_revision")
    previous = _read("PLM Item Revision", before) if before else None
    name = _bom_of(item_revision)
    bom = _read("PLM BOM", name) if name else None
    old_name = _bom_of(before, bom) if bom else None
    old = _read("PLM BOM", old_name) if old_name else None
    rows, missing = [], ""
    if not previous:
        missing = "There is no previous revision to compare with."
    elif not (bom and old):
        missing = "There is no BOM you can read on both revisions."
    else:
        rows = bom_logic.comparison_rows(bom_data.lines_of(old_name), bom_data.lines_of(name))
        titles = bom_data.component_titles([*old.lines, *bom.lines])
        for row in rows:
            row["title"] = titles.get(row["component"])
        names = bom_logic.cad_names(rows, bom_data.part_numbers([r["component"] for r in rows]))
        for row in rows:
            row["names"] = names[row["component"]]
            # The models to find it in, see the documents below.
            row["groups"] = ["Rev %s" % r.revision for r, qty in
                             ((previous, row["before"]), (revision, row["after"])) if qty]
    documents = [dict(d, group="Rev %s" % r.revision)
                 for r in (previous, revision) if r for d in _documents_of(r)]
    heading = "%s rev %s" % (revision.part_number, previous.revision if previous else revision.revision)
    if previous:
        heading += " with rev %s" % revision.revision
    return {"heading": heading, "rows": rows, "missing": missing, "documents": documents}


def _documents_of(revision):
    """The linked documents of a revision that the caller may see, with their usage."""
    links = {r.document: r.usage for r in revision.get("documents") or []}
    documents = frappe.get_list(
        "PLM Document", filters={"name": ["in", sorted(links) or [""]]},
        fields=["name", "title", "doc_type", "state", "version", "file", "checked_out_by"])
    for document in documents:
        document["usage"] = links[document["name"]]
    return documents


@frappe.whitelist(methods=["POST"])
def save_bom(item_revision, lines, quantity=None, modified=None):
    """Replace all lines of the revision's BOM, creating the BOM when there is none.

    ``modified`` is the stamp of the BOM the lines were read from ("" for none); a save
    over a BOM that has changed since is refused.
    """
    require_roles(*ROLES)
    lines = json_list(lines, dict)
    _read("PLM Item Revision", item_revision)
    # The BOM the screen shows: the Manufacturing one if there is one.
    found = bom_types.preferred(frappe.get_all(
        "PLM BOM", filters={"item_revision": item_revision}, fields=["name", "bom_type", "plant", "state"]))
    name = found and found["name"]
    if found and found.get("state") == "Cancelled":
        # It keeps the name of its type, and engineers cannot delete it.
        if bom_types.takes_default(found):
            frappe.throw(_("{0} is Cancelled. Ask a PLM Manager to delete it, then save again.").format(name))
        name = None
    if name:
        doc = frappe.get_doc("PLM BOM", name)
        doc.check_permission("write")
    else:
        doc = frappe.new_doc("PLM BOM")
        doc.item_revision = item_revision
    if modified is not None and modified != (str(doc.modified) if name else ""):
        frappe.throw(_("The BOM has changed since you opened it. Reload the page and try again."))
    if quantity is not None:
        doc.quantity = quantity
    doc.set("lines", [])
    for line in lines:
        doc.append("lines", {f: line[f] for f in bom_logic.LINE_FIELDS if f in line})
    doc.save() if name else doc.insert()
    return doc.name


@frappe.whitelist()
def search_components(text="", item_revision=None):
    """What can go on a BOM line: live part revisions, then ERPNext Items if readable."""
    require_roles(*ROLES)
    text = plain_text(text)
    named(item_revision)
    rows = frappe.get_list(
        "PLM Item Revision", filters={"state": ["in", ["Draft", "In Review", "Released"]]},
        or_filters=_matching(text),
        fields=["name", "title", "state", "stock_uom"], order_by="modified desc", limit=20)
    # No revision of the part itself: a part is not made of itself.
    part = item_revision and frappe.db.get_value("PLM Item Revision", item_revision, "part_number")
    own = set(frappe.get_all("PLM Item Revision", filters={"part_number": part}, pluck="name")) if part else set()
    out = [dict(r, component_type="PLM Item Revision") for r in rows if r["name"] not in own]
    if frappe.has_permission("Item", "read"):
        like = ["like", "%" + text + "%"]
        items = frappe.get_list(
            "Item", filters={"disabled": 0, "is_fixed_asset": 0}, or_filters={"name": like, "item_name": like} if text else None,
            fields=["name", "item_name", "stock_uom"], limit=20)
        out += [{"name": i["name"], "title": i.get("item_name"), "state": None,
                 "stock_uom": i.get("stock_uom"), "component_type": "Item"} for i in items]
    return out


@frappe.whitelist(methods=["POST"])
def add_document(item_revision, title, doc_type, usage="Reference"):
    """A new document linked to a Draft revision; returns its name."""
    require_roles(*ROLES)
    require_names(item_revision)
    revision = frappe.get_doc("PLM Item Revision", item_revision)
    revision.check_permission("write")
    if revision.state != "Draft":
        frappe.throw(_("Documents can only be added to a Draft revision."))
    document = frappe.new_doc("PLM Document")
    document.title, document.doc_type = plain_text(title), plain_text(doc_type)
    document.insert()
    # A refused save rolls the request back, the new document with it.
    revision.append("documents", {"document": document.name, "usage": plain_text(usage)})
    revision.save()
    return document.name


def _document(name):
    require_names(name)
    return frappe.get_doc("PLM Document", name)


@frappe.whitelist()
def get_document(name):
    """One document: who holds it, its versions and what the caller may do."""
    require_roles(*ROLES)
    doc = _document(name)
    doc.check_permission("read")
    draft = doc.state == "Draft"
    return {
        "name": doc.name, "title": doc.title, "doc_type": doc.doc_type, "state": doc.state,
        "version": doc.version, "checked_out_by": doc.checked_out_by, "held_by": _full_name(doc.checked_out_by),
        "is_sample": doc.get("is_sample"),
        "can_check_out": draft and not doc.checked_out_by,
        "can_check_in": draft and doc.checked_out_by == session_user(),
        "versions": _version_rows(doc)}


def _version_rows(doc):
    """Newest first, with who checked each version in by name and on which day."""
    today = today_date()
    return [dict({f: v.get(f) for f in ("version", "file", "comment", "checked_in_by",
                                        "checked_in_on")},
                 by=_full_name(v.get("checked_in_by")),
                 date=persona.short_date(v.get("checked_in_on"), today))
            for v in reversed(doc.get("versions") or [])]


def _full_name(user):
    return user and (frappe.db.get_value("User", user, "full_name") or user)


# The document's own methods check write permission and the check-out rules.
@frappe.whitelist(methods=["POST"])
def check_out(name):
    require_roles(*ROLES)
    _document(name).check_out()


@frappe.whitelist(methods=["POST"])
def check_in(name, file_url, comment=""):
    require_roles(*ROLES)
    _document(name).check_in(file_url, comment)


@frappe.whitelist(methods=["POST"])
def undo_check_out(name):
    require_roles(*ROLES)
    _document(name).undo_check_out()


def _rejection(rows):
    return "; ".join("%s: %s" % (r.get("user_name") or r.get("approver_role"), r.get("comment") or "")
                     for r in rows if r.get("decision") == eco_logic.DECIDED_REJECTED)


def _submit(doc):
    from frappe.model.workflow import apply_workflow

    apply_workflow(doc, "Submit for Approval")


def _open_change(item_revision):
    """A change that is still on its way with this revision; a second one could never be released."""
    change = _open_changes([item_revision]).get(item_revision)
    return change[0] if change else None


def _open_changes(revisions):
    """{revision: (change order, its state)} for the revisions on a change that is under way."""
    lines = frappe.get_all(
        "PLM ECO Item", fields=["parent", "item_revision_to"],
        filters={"item_revision_to": ["in", revisions], "parenttype": "PLM ECO"})
    if not lines:
        return {}
    states = [s for s in UNFINISHED if s != eco_logic.REJECTED]
    found = {r["name"]: r["state"] for r in frappe.get_all(
        "PLM ECO", fields=["name", "state"],
        filters={"name": ["in", sorted({l["parent"] for l in lines})], "state": ["in", states]})}
    return {l["item_revision_to"]: (l["parent"], found[l["parent"]])
            for l in lines if l["parent"] in found}


@frappe.whitelist()
def get_change_options(item_revision):
    """What the form that raises a change for a revision needs."""
    require_roles(*ROLES)
    revision = _read("PLM Item Revision", item_revision)
    open_change = _open_change(revision.name)
    return {"part": {k: revision.get(k) for k in ("name", "part_number", "revision", "title", "state")},
            "types": _change_types([] if practice.allows_new(revision.name) else [session_user()]),
            "open_change": open_change,
            "can_raise": revision.state == "Draft" and not open_change}


def _change_types(authors):
    """The types to choose from. One that nobody but the *authors* could approve says so and comes last;
    it stays on offer, because the role can still be granted while the change waits."""
    names = frappe.get_list("PLM ECO Type", pluck="name", order_by="name")
    roles = {name: [] for name in names}
    for row in frappe.get_all("PLM ECO Type Role", fields=["parent", "role"], order_by="idx", filters={
            "parent": ["in", names or [""]], "parenttype": "PLM ECO Type"}):
        roles[row["parent"]].append(row["role"])
    holders = notifications.users_by_role(
        {role for found in roles.values() for role in found} | set(eco_logic.DECIDER_ROLES))
    missing = {name: eco_logic.roles_without_decider(roles[name], holders, authors) for name in names}
    return [{"value": name, "label": name if not missing[name] else _(
        "{0} (nobody else can approve it yet: {1})").format(name, ", ".join(missing[name]))}
        for name in sorted(names, key=lambda name: bool(missing[name]))]


@frappe.whitelist(methods=["POST"])
def create_change(item_revision, title, eco_type, reason, effective_date=None, submit=0):
    """Raise a change for a Draft revision, and submit it if asked."""
    require_roles(*ROLES)
    revision = _read("PLM Item Revision", item_revision)
    open_change = _open_change(revision.name)
    if open_change:
        frappe.throw(_("{0} is already on the open change {1}").format(revision.name, open_change))
    previous = revision.get("previous_revision")
    if previous and frappe.db.get_value("PLM Item Revision", previous, "state") != "Released":
        previous = None
    doc = frappe.new_doc("PLM ECO")
    doc.title, doc.eco_type, doc.reason = title, eco_type, reason
    doc.effective_date = effective_date
    doc.requested_by = session_user()
    doc.append("affected_items", {"item_revision_from": previous, "item_revision_to": item_revision})
    doc.insert()
    if frappe.utils.cint(submit):
        _submit(doc)
    return doc.name


@frappe.whitelist(methods=["POST"])
def submit_change(eco):
    """Send a Draft change to approval."""
    require_roles(*ROLES)
    doc = _read("PLM ECO", eco)
    _submit(doc)
    return doc.name


@frappe.whitelist()
def get_change(eco):
    """Where a change is, for anyone who may read it."""
    require_roles(*READERS)
    doc = _read("PLM ECO", eco)
    doc.apply_fieldlevel_read_permissions()
    # submit_change takes the engineer's roles only.
    submitter = persona.has_any_role(frappe.get_roles(), ROLES + SUPERVISORS)
    asked = approvals.of_change(doc.name)
    eco_fields = ("name", "title", "state", "eco_type", "reason", "requested_by", "submitted_on",
                  "effective_date", "released_on", "impact_summary", "is_sample")
    return {
        "eco": dict({k: doc.get(k) for k in eco_fields},
                    effective=persona.short_date(doc.get("effective_date"), today_date())),
        "items": [{k: r.get(k) for k in ("name", "item_revision_from", "item_revision_to", "bom_from", "bom_to",
                                         "change_description", "disposition_of_stock")}
                  for r in doc.get("affected_items") or []],
        "approvals": asked,
        "rejection": _rejection(asked),
        # Empty for who may not read the impact: the field is hidden from them above.
        "impact": impact_logic.impact_table(doc.get("impact_json")),
        "can_submit": submitter and doc.state == eco_logic.DRAFT
        and bool(frappe.has_permission("PLM ECO", "write", doc.name)),
    }
