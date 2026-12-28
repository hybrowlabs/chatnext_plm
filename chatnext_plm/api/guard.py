# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""Role guard shared by the persona APIs. frappe is imported lazily."""
from contextlib import contextmanager
from datetime import date

from chatnext_plm.logic import persona

SUPERVISORS = persona.SUPERVISORS
# Setting up the site is not for PLM Managers, whom require_roles lets pass.
SETUP_ROLES = ("PLM Administrator", "System Manager")


def session_roles():
    import frappe

    return frappe.get_roles()


def require_roles(*allowed, roles=None):
    """Raise PermissionError unless the caller holds one of the allowed roles.

    PLM Admin and PLM Manager always pass. roles can be injected for tests.
    """
    held = session_roles() if roles is None else roles
    if persona.has_any_role(held, tuple(allowed) + SUPERVISORS):
        return held
    try:
        import frappe

        frappe.throw(frappe._("Not permitted"), frappe.PermissionError)
    except ImportError:
        pass
    raise PermissionError("Not permitted")


def may_set_up():
    return persona.has_any_role(session_roles(), SETUP_ROLES)


def require_setup_role():
    import frappe

    frappe.only_for(SETUP_ROLES)


def require_names(*values):
    """A request can send a filter where a name is expected, and Frappe would follow it."""
    if not all(isinstance(value, str) and value for value in values):
        import frappe

        frappe.throw(frappe._("Expected a record name"))


def named(value):
    """Whether an optional name was given. Only None and "" leave it out: an empty filter does not."""
    if value in (None, ""):
        return False
    require_names(value)
    return True


def plain_text(value):
    """What a caller typed, empty if left out. A request can send a list where text is expected."""
    if value is None:
        return ""
    if not isinstance(value, str):
        import frappe

        frappe.throw(frappe._("Expected text"))
    return value


def whole_number(value):
    """A request can send any text, or a list, where a number is expected."""
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        import frappe

        frappe.throw(frappe._("Expected a whole number"))


def parsed(value):
    """The JSON of a request; None, which fits no expected shape, when it is not JSON."""
    import frappe

    try:
        return frappe.parse_json(value)
    except ValueError:
        return None


def json_object(value):
    value = parsed(value)
    if not isinstance(value, dict):
        import frappe

        frappe.throw(frappe._("Expected a JSON object"))
    return value


def json_list(value, kind):
    """A list of dict or str. An object in its place could pass for an empty list."""
    value = parsed(value)
    if not isinstance(value, list) or not all(isinstance(entry, kind) for entry in value):
        import frappe

        frappe.throw(frappe._("Expected a JSON list of objects") if kind is dict
                     else frappe._("Expected a JSON list of names"))
    return value


@contextmanager
def readable_refusals():
    """Show the caller why a rule in logic/ refused.

    Those rules raise Python's own errors, which Frappe answers with a 500 and no reason.
    """
    import frappe

    try:
        yield
    except ValueError as e:
        frappe.throw(frappe._(str(e)))
    except PermissionError as e:
        frappe.throw(frappe._(str(e)), frappe.PermissionError)


def session_user():
    import frappe

    return frappe.session.user


def now():
    import frappe

    return frappe.utils.now_datetime()


def today_date():
    """The site's date, which decides whether a shown date needs its year."""
    import frappe

    return date.fromisoformat(str(frappe.utils.nowdate()))


def with_release_dates(revisions):
    today = today_date()
    for revision in revisions:
        revision["released"] = persona.short_date(revision.get("released_on"), today)
    return revisions
