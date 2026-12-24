# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Framework-free planning of what an ECO release changes.

Inputs are plain dicts so the plan can be unit-tested without a site:

* ``rows`` - the ECO's affected items (``item_revision_from``, ``item_revision_to``,
  ``bom_from``, ``bom_to``);
* ``revisions`` - ``{name: {"state", "part_number"}}`` for every Item Revision
  involved plus all other revisions of the same parts;
* ``boms`` - ``{name: {"state"}}`` for every PLM BOM involved.

The plan lists the state changes to apply, Item Revisions first (a BOM can only
be released once its components are). Applying it twice is harmless: already
released targets are skipped.
"""

from chatnext_plm.logic.bom_types import key, preferred

OPEN_STATES = ("Draft", "In Review")


def planned_changes(plan, get_value):
    """Each record a release plan moves, with its state now and after."""
    return [{"doctype": doctype, "name": name, "now": get_value(doctype, name, "state"), "after": after}
            for doctype, planned in (("PLM Item Revision", plan["revisions"]), ("PLM BOM", plan["boms"]))
            for name, after in planned.items()]


def shared_part_errors(targets, revisions):
    """A part has one Released revision, so an ECO may target only one per part."""
    by_part = {}
    for name in dict.fromkeys(targets):
        part = (revisions.get(name) or {}).get("part_number")
        if part:
            by_part.setdefault(part, []).append(name)
    return ["%s are revisions of the same part; an ECO can release only one." % " and ".join(names)
            for names in by_part.values() if len(names) > 1]


def row_errors(rows, revisions):
    """Rows release would refuse. Checked while they can still be edited."""
    errors = []
    for row in rows:
        to, frm = row.get("item_revision_to"), row.get("item_revision_from")
        target, source = revisions.get(to), revisions.get(frm)
        if target and target["state"] not in OPEN_STATES:
            errors.append("%s is %s; the new revision must be Draft or In Review."
                          % (to, target["state"]))
        if source and source["state"] not in ("Released", "Obsolete"):
            errors.append("%s is %s; only a Released revision can be replaced."
                          % (frm, source["state"]))
        if target and source and source["part_number"] != target["part_number"]:
            errors.append("%s and %s belong to different parts." % (frm, to))
    return errors


def affected_boms(rows, boms):
    """``(bom_from, bom_to)`` for each row, filled in from the rows' revisions.

    ``boms`` are ``{"name", "item_revision", "state", "bom_type", "plant"}`` records for the rows'
    revisions and for the BOMs already named. A revision's Manufacturing BOM is
    filled in before its others, and only a BOM of the same type and plant is replaced. A BOM
    of some other revision is dropped. The replaced BOM is only filled in next
    to a new one, so a part is never left without a BOM by default.
    """
    owner = {b["name"]: b["item_revision"] for b in boms}
    named = {b["name"]: b for b in boms}
    by_revision = {}
    for b in boms:
        by_revision.setdefault(b["item_revision"], []).append(b)
    pairs = []
    for row in rows:
        frm, to = row.get("item_revision_from"), row.get("item_revision_to")
        bom_from, bom_to = row.get("bom_from"), row.get("bom_to")
        if bom_from and owner.get(bom_from, frm) != frm:
            bom_from = None
        if bom_to and owner.get(bom_to, to) != to:
            bom_to = None
        new = preferred(by_revision.get(to) or []) or {}
        if not bom_to and new.get("state") in OPEN_STATES + ("Released",):
            bom_to = new["name"]
        if bom_to and not bom_from:
            wanted = key(named.get(bom_to) or {})
            bom_from = next((b["name"] for b in by_revision.get(frm) or []
                             if b.get("state") == "Released" and key(b) == wanted), None)
        pairs.append((bom_from, bom_to))
    return pairs


def plan_release(eco_name, rows, revisions, boms):
    """Return ``{"errors": [...], "revisions": {name: state}, "boms": {name: state}}``.

    ``revisions``/``boms`` in the result hold the new state per record, in
    application order (dicts preserve insertion order).
    """
    errors = []
    rev_changes = {}
    bom_changes = {}
    targets = {r["item_revision_to"] for r in rows if r.get("item_revision_to")}
    errors += shared_part_errors([r.get("item_revision_to") for r in rows], revisions)

    for row in rows:
        to, frm = row.get("item_revision_to"), row.get("item_revision_from")
        if not to:
            errors.append("An affected item has no target revision.")
            continue
        target = revisions.get(to)
        if not target:
            errors.append("Revision %s does not exist." % to)
            continue
        if target["state"] in OPEN_STATES:
            rev_changes[to] = "Released"
        elif target["state"] == "Released" and target.get("eco") == eco_name:
            pass  # already released by this ECO (re-run)
        else:
            errors.append("%s is %s and cannot be released." % (to, target["state"]))
            continue
        if frm:
            source = revisions.get(frm)
            if not source:
                errors.append("Revision %s does not exist." % frm)
            elif source["part_number"] != target["part_number"]:
                errors.append("%s and %s belong to different parts." % (frm, to))
            elif source["state"] not in ("Released", "Obsolete"):
                errors.append("%s is %s; only a Released revision can be replaced."
                              % (frm, source["state"]))
        # At most one Released revision per part number.
        for name, rev in revisions.items():
            if (rev["part_number"] == target["part_number"] and name != to
                    and name not in targets and rev["state"] == "Released"):
                rev_changes[name] = "Obsolete"
        if frm and revisions.get(frm, {}).get("state") == "Released":
            rev_changes[frm] = "Obsolete"

    for row in rows:
        bom_to, bom_from = row.get("bom_to"), row.get("bom_from")
        if bom_to:
            state = (boms.get(bom_to) or {}).get("state")
            if state in OPEN_STATES:
                bom_changes[bom_to] = "Released"
            elif state != "Released":
                errors.append("BOM %s is %s and cannot be released." % (bom_to, state))
        if bom_from and bom_to and key(boms.get(bom_from) or {}) != key(boms.get(bom_to) or {}):
            errors.append("%s and %s are BOMs of different types or plants." % (bom_from, bom_to))
        if bom_from and bom_from != bom_to and (boms.get(bom_from) or {}).get("state") == "Released":
            bom_changes[bom_from] = "Obsolete"
    return {"errors": errors, "revisions": rev_changes, "boms": bom_changes}
