# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The guided first change: which step a sample part is at, and who does it. Framework-free."""
from urllib.parse import quote

from chatnext_plm.logic import eco_logic

ENGINEER, MANAGER = "PLM Engineer", "PLM Manager"
REVISE, RAISE, SUBMIT, APPROVE, RELEASE, SEE_ITEM = range(6)
TITLES = ("Create the next revision", "Raise a change", "Submit it for approval", "Approve the change",
          "Release the change", "See the updated Item in ERPNext")
OPEN = ("Open the part", "Raise the change", "Open the change", "Review the change", "Open the release",
        "Open the Item")
NO_ITEM = "You need an ERPNext role that reads Items to open the Item itself."
AT_STATE = {eco_logic.DRAFT: SUBMIT, eco_logic.REJECTED: SUBMIT, eco_logic.SUBMITTED: APPROVE,
            eco_logic.IN_APPROVAL: APPROVE, eco_logic.APPROVED: RELEASE, eco_logic.RELEASED: SEE_ITEM}


def position(revision, change):
    """The step to do now. ``revision`` is the newest one of the part, ``change`` its open change order."""
    if not revision.get("previous_revision"):
        return REVISE
    if revision.get("state") == eco_logic.RELEASED:
        return SEE_ITEM
    return AT_STATE[change["state"]] if change else RAISE


def in_review(step, revision):
    """Sent for review on its own, the revision cannot go on a change."""
    return step == RAISE and revision["state"] == "In Review"


def page(step, revision, change, sees_item=True):
    """The normal page on which the step is done. Who may not read Items sees the result on the part."""
    if step == SEE_ITEM and not sees_item:
        step = REVISE
    if step == SEE_ITEM:
        return "/desk/item/" + quote(revision.get("erpnext_item") or revision["part_number"], safe="")
    if in_review(step, revision):
        return "/plm/part/" + quote(revision["name"], safe="")
    if step in (REVISE, RAISE):
        return "/plm/%s/%s" % (("part", "new-change")[step], quote(revision["name"], safe=""))
    return "/plm/%s/%s" % ({SUBMIT: "change", APPROVE: "review", RELEASE: "release"}[step],
                           quote(change["name"], safe=""))


def note(step, revision, change):
    """What is unusual about this step, or None."""
    if in_review(step, revision):
        return "The revision was sent for review by itself. A PLM Manager returns it to Draft, then an engineer raises the change."
    if step == SUBMIT and change["state"] == eco_logic.REJECTED:
        return "The change was rejected. Move it back to Draft, then submit it again."
    if step == SEE_ITEM and revision.get("sync_status") == "Failed":
        return "ERPNext did not accept the update. The sync log says why."
    if step == SEE_ITEM and revision.get("sync_status") != "Synced":
        return "PLM is sending the new revision to ERPNext. Reload this page in a moment."
    return None


def roles(step, approver_roles):
    """The roles that can do the step: one of them is enough, except that each approver role decides once."""
    return {APPROVE: list(approver_roles), RELEASE: [MANAGER], SEE_ITEM: []}.get(step, [ENGINEER])


def guide(revision, change, approver_roles, people, held, decides, sees_item=True):
    """Every step with its state. ``people`` is {role: names of those who can do it}, ``held`` the
    caller's roles, ``decides`` whether the caller may approve this change, and ``sees_item`` whether the
    caller may open the ERPNext Item."""
    now = position(revision, change)
    finished = now == SEE_ITEM and revision.get("sync_status") == "Synced"
    open_item = OPEN[SEE_ITEM if sees_item else REVISE]
    out = []
    for step, title in enumerate(TITLES):
        wanted = [MANAGER] if step == now and in_review(step, revision) else roles(step, approver_roles)
        current = step == now and not finished
        mine = current and (not wanted or bool(set(wanted) & set(held))) and (step != APPROVE or decides)
        missing = [role for role in wanted if not people.get(role)] if step >= now and not finished else []
        out.append({
            "key": step, "number": step + 1, "title": title,
            "status": "Done" if step < now or finished else "Now" if current else "Later",
            "role": ", ".join(wanted) or "Anyone",
            "people": ", ".join(dict.fromkeys(name for role in wanted for name in people.get(role, []))),
            "missing": ", ".join(missing), "mine": bool(mine),
            "open": open_item if step == SEE_ITEM else OPEN[REVISE if in_review(step, revision) else step],
            "page": page(step, revision, change, sees_item) if current or (finished and step == SEE_ITEM) else None,
            "note": note(step, revision, change) if current else None,
        })
    return {"steps": out, "now": None if finished else out[now], "finished": finished,
            "part": revision["part_number"], "item": page(SEE_ITEM, revision, change, sees_item),
            "open_item": open_item, "item_note": None if sees_item else NO_ITEM}
