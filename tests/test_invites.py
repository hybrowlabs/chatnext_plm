# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Inviting the first users (#789)."""
import json
import sys
import types
import unittest

from chatnext_plm import permissions_matrix as pm
from chatnext_plm.logic import team
from tests.fake_frappe import FrappeTest, Row

ENGINEER, APPROVER, MANAGER = pm.ENGINEER, pm.APPROVER, pm.MANAGER


class TestTeam(unittest.TestCase):
    def gaps(self, people, approvers=(APPROVER,)):
        holders = team.with_invited({}, [(user, role) for user, roles in people.items() for role in roles])
        return team.gaps(set(approvers), holders)

    def test_every_role_but_the_service_role_is_offered_once(self):
        self.assertEqual(set(team.INVITE_ROLES), set(pm.ROLES) - {pm.SYNC})
        self.assertEqual(list(team.STARTER_ROLES), [ENGINEER, APPROVER, MANAGER, pm.VIEWER])
        self.assertEqual(len(team.INVITE_ROLES),
                         len(team.STARTER_ROLES) + len(team.MORE_ROLES) + len(team.OUTSIDE_ROLES))

    def test_an_engineer_alone_cannot_finish_a_change(self):
        self.assertEqual(self.gaps({"a": [ENGINEER]}),
                         [(team.NO_APPROVER, [APPROVER]), (team.NO_MANAGER, [MANAGER])])

    def test_one_person_with_every_role_needs_a_second(self):
        self.assertEqual(self.gaps({"a": [ENGINEER, APPROVER, MANAGER]}),
                         [(team.OWN_APPROVAL, ["a"]), (team.OWN_RELEASE, ["a"])])

    def test_two_people_are_enough_for_a_small_team(self):
        self.assertEqual(self.gaps({"a": [ENGINEER], "b": [MANAGER]}, [MANAGER]), [])
        self.assertEqual(self.gaps({"a": [ENGINEER, MANAGER], "b": [ENGINEER, MANAGER]}, [MANAGER]), [])

    def test_a_missing_engineer_or_change_type_is_named(self):
        self.assertEqual(self.gaps({"b": [MANAGER, APPROVER]}), [(team.NO_ENGINEER, [ENGINEER])])
        self.assertEqual(self.gaps({"a": [ENGINEER], "b": [MANAGER]}, []), [(team.NO_CHANGE_TYPE, [""])])


class User(Row):
    """A User as Frappe saves it: with a role profile, only the roles of the profile stay."""

    def __init__(self, test, values):
        super().__init__(values, flags=Row(), roles=[Row(r) for r in values.get("roles", [])])
        self.__dict__["test"] = test

    def insert(self):
        self.name = self.email
        if self.email in self.test.refused:
            raise self.test.refused[self.email]
        self.enabled, self.full_name = 1, self.first_name
        self.flags.email_sent = self.send_welcome_email
        self.test.frappe.local.message_log.append("Welcome email sent")
        self.save()

    def add_roles(self, role):
        self.roles.append(Row(role=role))
        self.save()

    def save(self):
        if self.role_profile:
            self.roles[:] = [r for r in self.roles if r.role in self.role_profile]
        self.test.store(self)


class TestInvite(FrappeTest):
    def setUp(self):
        super().setUp()
        f = self.frappe
        f.roles = ["System Manager"]
        f.tables.update({"User": [], "Has Role": [], "PLM ECO Type": [{"name": "Design Change"}], "PLM ECO Type Role": [
            {"role": APPROVER, "parent": "Design Change", "parenttype": "PLM ECO Type"}]})
        f.NameError = type("NameError", (Exception,), {})
        f.db.DataError = type("DataError", (Exception,), {})
        f.local = types.SimpleNamespace(message_log=["earlier"])
        f.get_message_log = lambda: list(f.local.message_log)
        f.parse_json = lambda value: json.loads(value) if isinstance(value, str) else value
        f.utils.strip_html = lambda text: text
        f.utils.validate_email_address = lambda text: text if text.count("@") == 1 and " " not in text else ""
        f.db.savepoint = self.savepoint
        f.db.rollback = self.rollback
        f.get_doc = self.get_doc
        self.muted, self.account = False, Row()
        f.are_emails_muted = lambda: self.muted
        path = "frappe.email.doctype.email_account.email_account"
        module = types.ModuleType(path)
        module.EmailAccount = types.SimpleNamespace(find_default_outgoing=lambda: self.account)
        self.account.awaiting_password = 0
        parts = path.split(".")
        sys.modules.update({".".join(parts[:n]): types.ModuleType(".".join(parts[:n])) for n in range(2, len(parts))})
        sys.modules[path] = module
        self.refused = {}
        self.api = self.load("api.invites")

    def savepoint(self, name):
        self.kept = json.dumps([self.frappe.tables["User"], self.frappe.tables["Has Role"]])

    def rollback(self, save_point):
        self.frappe.tables["User"], self.frappe.tables["Has Role"] = json.loads(self.kept)

    def get_doc(self, doctype, name=None):
        if name is None:
            return User(self, {k: v for k, v in doctype.items() if k != "doctype"})
        row = next(u for u in self.frappe.tables["User"] if u["name"] == name)
        roles = [{"role": r["role"]} for r in self.frappe.tables["Has Role"] if r["parent"] == name]
        return User(self, dict(row, roles=roles))

    def store(self, user):
        tables = self.frappe.tables
        tables["User"] = [u for u in tables["User"] if u["name"] != user.name]
        tables["User"].append({k: v for k, v in user.items() if k not in ("flags", "roles")})
        tables["Has Role"] = [r for r in tables["Has Role"] if r["parent"] != user.name]
        tables["Has Role"] += [{"parent": user.name, "parenttype": "User", "role": r.role} for r in user.roles]

    def existing(self, email, *roles, **values):
        self.store(User(self, dict({"name": email, "email": email, "enabled": 1, "full_name": email.split("@")[0],
                                    "roles": [{"role": r} for r in roles]}, **values)))

    def invite(self, *people):
        return self.api.invite_people(json.dumps([
            dict(zip(("full_name", "email", "role"), person)) for person in people]))

    def statuses(self, answer):
        return [r["status"] for r in answer["results"]]

    def held(self, email):
        return [r["role"] for r in self.frappe.tables["Has Role"] if r["parent"] == email]

    def test_running_it_twice_creates_nobody_twice(self):
        people = [("Asha", " Asha@Example.com ", ENGINEER), ("Ravi", "ravi@example.com", APPROVER)]
        first = self.invite(*people)
        self.assertEqual(self.statuses(first), ["created", "created"])
        self.assertEqual([r["invited"] for r in first["results"]], [True, True])
        again = self.invite(*people)
        self.assertEqual(self.statuses(again), ["unchanged", "unchanged"])
        self.assertEqual([r["invited"] for r in again["results"]], [False, False])
        self.assertEqual(sorted(u["name"] for u in self.frappe.tables["User"]),
                         ["asha@example.com", "ravi@example.com"])
        self.assertEqual(self.held("asha@example.com"), [ENGINEER])
        self.assertEqual(self.frappe.local.message_log, ["earlier"])

    def test_an_existing_user_keeps_their_other_roles(self):
        self.existing("asha@example.com", "Stock User", pm.VIEWER)
        self.assertEqual(self.statuses(self.invite(("", "asha@example.com", ENGINEER))), ["added"])
        self.assertEqual(self.held("asha@example.com"), ["Stock User", pm.VIEWER, ENGINEER])

    def test_a_role_that_the_save_drops_is_reported_and_nothing_changes(self):
        self.existing("asha@example.com", "Stock User", role_profile=["Stock User"])
        answer = self.invite(("", "asha@example.com", ENGINEER))
        self.assertEqual(self.statuses(answer), ["failed"])
        self.assertIn("role profile", answer["results"][0]["reason"])
        self.assertEqual(self.held("asha@example.com"), ["Stock User"])

    def test_a_bad_row_does_not_lose_the_others(self):
        f = self.frappe
        self.existing("off@example.com", enabled=0)
        self.existing("root@example.com", name="Administrator")
        self.refused = {"x%d@example.com" % n: kind("Refused") for n, kind in enumerate(
            (f.ValidationError, f.NameError, f.PermissionError, f.db.DataError))}
        bad = [("", "new@example.com", ENGINEER), ("Two", "a@example.com, b@example.com", ENGINEER),
               ("None", "", ENGINEER), ("Off", "off@example.com", ENGINEER), ("Root", "root@example.com", MANAGER),
               *[("X", address, ENGINEER) for address in self.refused]]
        answer = self.invite(*bad, ("Asha", "asha@example.com", ENGINEER))
        self.assertEqual(self.statuses(answer), ["failed"] * len(bad) + ["created"])
        self.assertTrue(all(r["reason"] for r in answer["results"][:-1]))
        self.assertEqual({r["parent"] for r in f.tables["Has Role"]}, {"asha@example.com"})
        self.assertEqual(f.local.message_log, ["earlier"])

    def test_no_other_role_can_be_granted(self):
        for role in ("System Manager", pm.SYNC, "Accounts Manager", "", ["PLM Engineer"], None):
            with self.subTest(role=role):
                self.assertEqual(self.statuses(self.invite(("Asha", "asha@example.com", role))), ["failed"])
        self.assertEqual(self.frappe.tables["User"], [])

    def test_only_a_system_manager_can_invite(self):
        self.existing("sam@example.com", "System Manager")
        for role in (pm.ADMIN, MANAGER, ENGINEER):
            self.frappe.roles = [role]
            with self.subTest(role), self.assertRaises(self.frappe.PermissionError):
                self.invite(("Me", "me@example.com", MANAGER))
        self.assertEqual(len(self.frappe.tables["User"]), 1)
        self.frappe.roles = [pm.ADMIN]
        options = self.api.get_invite_options()
        self.assertEqual((options["may_invite"], options["ask"]), (False, ["sam"]))
        self.frappe.roles = [MANAGER]
        with self.assertRaises(self.frappe.PermissionError):
            self.api.get_invite_options()

    def test_without_mail_the_user_is_created_and_not_called_invited(self):
        cases = {"muted": lambda: setattr(self, "muted", True),
                 "no password": lambda: setattr(self.account, "awaiting_password", 1),
                 "no account": lambda: setattr(self, "account", None)}
        for case, make in cases.items():
            self.muted, self.account = False, Row(awaiting_password=0)
            make()
            with self.subTest(case):
                self.assertFalse(self.api.get_invite_options()["mail_ready"])
                answer = self.invite(("Asha", "%s@example.com" % case.replace(" ", "."), ENGINEER))
                self.assertFalse(answer["mail_ready"])
                self.assertEqual([(r["status"], r["invited"]) for r in answer["results"]], [("created", False)])

    def test_the_answer_holds_no_password_or_key(self):
        result = self.invite(("Asha", "asha@example.com", ENGINEER))["results"][0]
        self.assertEqual(set(result), {"email", "role", "status", "invited", "reason"})

    def test_a_request_that_is_not_a_short_list_is_refused(self):
        for people in ("no list", "[]", '"text"', '{"email": "a@example.com"}', json.dumps([{}] * 51)):
            with self.subTest(people[:20]), self.assertRaises(self.frappe.ValidationError):
                self.api.invite_people(people)
        self.assertEqual([r["status"] for r in self.api.invite_people('["text"]')["results"]], ["failed"])

    def test_the_sample_change_type_asks_for_nobody(self):
        def kinds():
            return [w["kind"] for w in self.api.get_invite_options()["warnings"]]

        with_own_type = kinds()
        self.frappe.tables["PLM ECO Type"].append({"name": "Sample Change", "is_sample": 1})
        self.frappe.tables["PLM ECO Type Role"].append(
            {"role": "PLM Quality Manager", "parent": "Sample Change", "parenttype": "PLM ECO Type"})
        self.assertEqual(kinds(), with_own_type)
        del self.frappe.tables["PLM ECO Type"][0]
        self.assertIn(team.NO_CHANGE_TYPE, kinds())

    def test_the_warnings_follow_what_was_typed_and_then_what_was_saved(self):
        def kinds(answer):
            return [w["kind"] for w in answer["warnings"]]
        one = [{"full_name": "Asha", "email": "asha@example.com", "role": ENGINEER}]
        two = [*one, *({"full_name": "Ravi", "email": "ravi@example.com", "role": r} for r in (APPROVER, MANAGER))]
        self.assertEqual(kinds(self.api.get_invite_options()), ["no_engineer", "no_approver", "no_manager"])
        self.assertEqual(kinds(self.api.get_invite_options(json.dumps(one))), ["no_approver", "no_manager"])
        self.assertEqual(kinds(self.api.get_invite_options(json.dumps(two))), [])
        self.assertEqual(self.frappe.tables["User"], [])
        self.assertEqual(kinds(self.api.invite_people(two)), [])
        self.frappe.tables["Has Role"] = [{"parent": "asha@example.com", "parenttype": "User", "role": r}
                                          for r in (ENGINEER, APPROVER, MANAGER)]
        texts = [w["text"] for w in self.api.get_invite_options()["warnings"]]
        self.assertEqual(texts, ["Nobody else can approve the changes of Asha. Add a second person.",
                                 "Nobody else can release the parts of Asha. Add a second PLM Manager."])


if __name__ == "__main__":
    unittest.main()
