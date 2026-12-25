# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""The steps of the guided setup, and when each is done. Nothing here imports frappe.

A step counts as done by what is on the site, never because someone clicked through it.
Add a step to STEPS only when the page can do it: the page shows every step listed here.
"""

from chatnext_plm.logic import readiness

SITE, PROFILE, DATA, PEOPLE, FINISH = "site", "profile", "data", "people", "finish"
STEPS = ((SITE, "Check the site"), (PROFILE, "Choose a setup"), (DATA, "Bring in data"),
         (PEOPLE, "Invite people"), (FINISH, "Finish"))
KEYS = tuple(key for key, _ in STEPS)

# Readiness checks that another step takes care of.
OWN_STEP = {"change_types": PROFILE, "people": PEOPLE}


def site_checks(checks):
    """The readiness checks for the first step, what needs work first."""
    order = (readiness.FAIL, readiness.WARNING, readiness.PASS)
    return sorted((check for check in checks if OWN_STEP.get(check["key"]) not in KEYS),
                  key=lambda check: order.index(check["status"]))


def site(checks):
    """(done, note). A warning does not keep the step open: PLM works without it."""
    def named(status):
        return [check["label"].lower() for check in checks if check["status"] == status]

    failed, warned = named(readiness.FAIL), named(readiness.WARNING)
    if failed:
        return False, "%s to fix: %s" % (_things(failed), ", ".join(failed))
    if warned:
        return True, "%s to check: %s" % (_things(warned), ", ".join(warned))
    return True, "Everything is ready"


def _things(found):
    return "1 thing" if len(found) == 1 else "%d things" % len(found)


def profile(type_names, applied, series):
    """(done, note). applied: the title of the profile that the change types match, if any."""
    if not type_names:
        return False, "No change type yet, so nobody can submit a change"
    chosen = applied or ("1 change type" if len(type_names) == 1 else "%d change types" % len(type_names))
    return True, "%s, parts numbered %s" % (chosen, series)


def data(own_parts, sample_records):
    """(done, note). own_parts: the part numbers that are not samples."""
    if not own_parts and not sample_records:
        return False, "No parts yet. Engineers can also create them later"
    found = [(own_parts, "part"), (sample_records, "sample record")]
    return True, " and ".join("%d %s%s" % (count, thing, "" if count == 1 else "s")
                              for count, thing in found if count)


def people(check):
    """(done, note). check: the readiness check on who can make, approve and release a change."""
    return check["status"] == readiness.PASS, check["fix"].rstrip(".")


def steps(found):
    """The steps for the page. found: {key: (done, note)} for every step but the last."""
    return [{"key": key, "label": label, "done": found[key][0], "note": found[key][1]}
            for key, label in STEPS if key != FINISH]


# The checklist on the administrator's page: (key, label, route, the DocType its reader must be able to read).
# The site comes first, but it is the only slow one to find out, see checklist_done.
READY, CHOSEN, PARTS, TEAM, RELEASED, SYNCED = "ready", "chosen", "parts", "team", "released", "synced"
CHECKLIST = (
    (READY, "Site is ready", "/plm/setup", None),
    (CHOSEN, "Setup is chosen", "/plm/setup", None),
    (PARTS, "Parts are brought in or created", "/plm/setup?step=data", None),
    (TEAM, "An engineer and a separate manager are set up", "/plm/setup?step=people", None),
    (RELEASED, "First change is released", "/plm/changes", "PLM ECO"),
    (SYNCED, "First release is in ERPNext", "/plm/sync-log", None),
)


def checklist_done(found):
    """Whether nothing is left, judged without the site check: a site that did all this is ready.

    found: {key: done}. An item that does not apply to the site is left out of it.
    """
    return all(done for key, done in found.items() if key != READY)


def checklist(found, may_read, guide=False):
    """The rows for the page. may_read tells whether the caller can open a DocType, and guide whether
    the guided first change has something to show."""
    rows = [{"name": key, "label": label, "done": bool(found[key]),
             "route": route if doctype is None or may_read(doctype) else None}
            for key, label, route, doctype in CHECKLIST if key in found]
    for row in rows:
        if guide and row["name"] == RELEASED:
            row["route"] = "/plm/first-change"
    return rows


def resume_at(saved):
    """The step to open. A saved step can be unknown after an upgrade or a downgrade."""
    return saved if saved in KEYS else KEYS[0]
