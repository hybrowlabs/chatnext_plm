# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Inviting the first users. Only a System Manager creates users or grants roles."""

import frappe
from frappe import _

from chatnext_plm.api.guard import require_setup_role
from chatnext_plm.chatnext_plm.notifications import users_by_role
from chatnext_plm.logic import team

SYSTEM_MANAGER = "System Manager"
SAVEPOINT = "plm_invite_user"
MOST_ROWS = 50  # Frappe refuses more than about 60 new users an hour


@frappe.whitelist()
def get_invite_options(people: list | str | None = None):
    """The roles to choose from, whether the caller may invite and mail goes out, and what the team
    would still lack once these people are added."""
    require_setup_role()
    may_invite = SYSTEM_MANAGER in frappe.get_roles()
    return {
        "may_invite": may_invite,
        "ask": [] if may_invite else _names(users_by_role([SYSTEM_MANAGER])[SYSTEM_MANAGER]),
        "mail_ready": _mail_ready(),
        "roles": [{"role": role, "label": _(role), "description": _(description), "group": group}
                  for group, roles in (("starter", team.STARTER_ROLES), ("more", team.MORE_ROLES),
                                       ("outside", team.OUTSIDE_ROLES))
                  for role, description in roles.items()],
        "warnings": _warnings(_planned(_rows(people))),
    }


@frappe.whitelist(methods=["POST"])
def invite_people(people: list | str):
    """Create each person as a user, or add the role to the user they already are.

    Returns a result for each row, in order. A row that is refused changes nothing."""
    require_setup_role()
    frappe.only_for((SYSTEM_MANAGER,))
    rows = _rows(people)
    if not rows:
        frappe.throw(_("Add at least one person"))
    if len(rows) > MOST_ROWS:
        frappe.throw(_("Invite at most {0} people at a time").format(MOST_ROWS))
    mail_ready = _mail_ready()
    results = [_invite(row, mail_ready) for row in rows]
    return {"mail_ready": mail_ready, "results": results, "warnings": _warnings()}


def _rows(people):
    rows = frappe.parse_json(people) if people else []
    if not isinstance(rows, list):
        frappe.throw(_("Expected a list of people"))
    return [_clean(row) for row in rows]


def _clean(row):
    row = row if isinstance(row, dict) else {}
    values = {field: row.get(field) for field in ("full_name", "email", "role")}
    row = frappe._dict({field: value.strip() if isinstance(value, str) else "" for field, value in values.items()})
    row.email = row.email.lower()
    return row


def _planned(rows):
    return [(row.email, row.role) for row in rows if row.email and row.role in team.INVITE_ROLES]


def _invite(row, mail_ready):
    result = {"email": row.email, "role": row.role, "invited": False, "reason": ""}
    messages = frappe.get_message_log()
    frappe.db.savepoint(SAVEPOINT)
    try:
        result["status"], result["invited"] = _add(row, mail_ready)
    except (frappe.ValidationError, frappe.NameError, frappe.PermissionError, frappe.db.DataError) as error:
        frappe.db.rollback(save_point=SAVEPOINT)  # gate: ok - rolls back to the savepoint only
        result["status"] = "failed"
        result["reason"] = frappe.utils.strip_html(str(error)) or type(error).__name__
    frappe.local.message_log = messages  # each row has its own result, so no pop-ups
    return result


def _add(row, mail_ready):
    """(what happened, whether an invitation is on its way)."""
    _check(row)
    known = frappe.db.get_value("User", {"email": row.email}, ["name", "enabled"], as_dict=True)
    if not known:
        user = frappe.get_doc({"doctype": "User", "email": row.email, "first_name": row.full_name,
                               "send_welcome_email": int(mail_ready), "roles": [{"role": row.role}]})
        user.insert()
        _check_granted(user, row.role)
        return "created", bool(user.flags.email_sent)
    if known.name in ("Administrator", "Guest"):
        frappe.throw(_("This is the address of a built-in account. Use a personal address"))
    if not known.enabled:
        frappe.throw(_("This user is disabled. Enable the user first"))
    user = frappe.get_doc("User", known.name)
    if row.role in _held(user):
        return "unchanged", False
    user.add_roles(row.role)
    _check_granted(user, row.role)
    return "added", False


def _check(row):
    if row.role not in team.INVITE_ROLES:
        frappe.throw(_("Choose one of the listed roles"))
    if not row.email or frappe.utils.validate_email_address(row.email) != row.email:
        frappe.throw(_("Enter one valid email address"))
    if not row.full_name and not frappe.db.exists("User", {"email": row.email}):
        frappe.throw(_("Enter a name"))


def _held(user):
    return {row.role for row in user.roles}


def _check_granted(user, role):
    """Saving a user drops roles that their role profile or user type does not have."""
    if role not in _held(user):
        frappe.throw(_("The role was not added. Check that it is enabled, and add it to the user's role profile "
                       "if they have one"))


def _mail_ready():
    from frappe.email.doctype.email_account.email_account import EmailAccount

    if frappe.are_emails_muted():
        return False
    account = EmailAccount.find_default_outgoing()
    return bool(account and not account.get("awaiting_password"))


def _warnings(planned=()):
    # The sample change type goes with the samples, and only samples use it.
    types = frappe.get_all("PLM ECO Type", filters={"is_sample": 0}, pluck="name")
    approver_roles = set(frappe.get_all(
        "PLM ECO Type Role", filters={"parenttype": "PLM ECO Type", "parent": ["in", types or [""]]}, pluck="role"))
    holders = team.with_invited(users_by_role(team.roles_to_look_up(approver_roles)), planned)
    texts = {
        team.NO_CHANGE_TYPE: _("There are no change types yet, so nobody can submit a change. Choose a setup first."),
        team.NO_ENGINEER: _("Nobody can submit a part or a change. Add a {0}."),
        team.NO_APPROVER: _("Nobody can approve a change. Add a {0}."),
        team.NO_MANAGER: _("Nobody can release a part or a change. Add a {0}."),
        team.OWN_APPROVAL: _("Nobody else can approve the changes of {0}. Add a second person."),
        team.OWN_RELEASE: _("Nobody else can release the parts of {0}. Add a second PLM Manager."),
    }
    people = (team.OWN_APPROVAL, team.OWN_RELEASE)
    return [{"kind": kind, "text": texts[kind].format(
        ", ".join(_names(about) if kind in people else map(_, about)))}
        for kind, about in team.gaps(approver_roles, holders)]


def _names(users):
    """Full names, or the address of someone who is not a user yet."""
    names = {row.name: row.full_name for row in frappe.get_all(
        "User", filters={"name": ["in", list(users) or [""]]}, fields=["name", "full_name"])}
    return [names.get(user) or user for user in users]
