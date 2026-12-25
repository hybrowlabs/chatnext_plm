# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""The steps of the guided setup, and when each is done. Nothing here imports frappe.

A step counts as done by what is on the site, never because someone clicked through it.
Add a step to STEPS only when the page can do it: the page shows every step listed here.
"""

from chatnext_plm.logic import readiness

SITE, PROFILE, PEOPLE, FINISH = "site", "profile", "people", "finish"
STEPS = ((SITE, "Check the site"), (PROFILE, "Choose a setup"), (FINISH, "Finish"))
KEYS = tuple(key for key, _ in STEPS)

# Readiness checks that another step takes care of, once there is such a step.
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


def steps(found):
    """The steps for the page. found: {key: (done, note)} for every step but the last."""
    return [{"key": key, "label": label, "done": found[key][0], "note": found[key][1]}
            for key, label in STEPS if key != FINISH]


def resume_at(saved):
    """The step to open. A saved step can be unknown after an upgrade or a downgrade."""
    return saved if saved in KEYS else KEYS[0]
