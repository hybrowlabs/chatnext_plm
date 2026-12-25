# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The readiness check names what would stop PLM from working (#786)."""

import contextlib
import pathlib
import re
import sys
import types
import unittest

from chatnext_plm.logic import readiness
from chatnext_plm.logic.readiness import FAIL, PASS, WARNING
from tests.fake_frappe import FrappeTest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def user(name, *roles, enabled=1):
    return {"name": name, "enabled": enabled, "roles": roles}


class ReadinessTest(FrappeTest):
    """A site where every check passes. Each test breaks one thing."""

    def setUp(self):
        super().setUp()
        self.frappe.session.user = "admin@example.com"
        self.frappe.roles = ["PLM Administrator"]
        self.errors = []
        self.frappe.log_error = lambda title: self.errors.append(title)
        self.frappe.only_for = self.only_for
        self.frappe.scrub = lambda name: name.replace(" ", "_").lower()
        self.frappe.is_setup_complete = lambda: True
        self.versions = {"frappe": "16.68.0", "erpnext": "16.64.1"}
        self.frappe.get_installed_apps = lambda: list(self.versions)
        self.frappe.get_attr = lambda path: self.versions[path.split(".")[0]]
        self.queues, self.inactive, self.process = ["default", "short", "long"], False, True
        self.muted, self.account = False, "Outgoing"
        self.install_frappe_modules()
        self.frappe.singles["PLM Settings", "enable_release_sync"] = 1
        self.frappe.tables.update({doctype: [{"name": "One"}] for doctype in ("Company", "Item Group", "UOM")})
        self.types(Design=["PLM Approver"])
        self.users(user("eve@example.com", "PLM Engineer"), user("ann@example.com", "PLM Approver"),
                   user("max@example.com", "PLM Manager"))

    def only_for(self, roles):
        if not set(roles) & set(self.frappe.roles):
            raise self.frappe.PermissionError

    def install_frappe_modules(self):
        def module(path, **names):
            parts = path.split(".")
            for n in range(2, len(parts) + 1):
                sys.modules.setdefault(".".join(parts[:n]), types.ModuleType(".".join(parts[:n])))
            vars(sys.modules[path]).update(names)

        module("frappe.desk.doctype.system_health_report.system_health_report",
               no_wait=lambda function: contextlib.nullcontext())
        module("frappe.utils.background_jobs", get_redis_conn=None,
               generate_qname=lambda queue: "bench:" + queue,
               get_workers=lambda: [types.SimpleNamespace(
                   queue_names=lambda: ["bench:" + queue for queue in self.queues])])
        module("frappe.utils.scheduler", is_scheduler_inactive=lambda verbose: self.inactive,
               is_schduler_process_running=lambda: self.process)
        self.frappe.are_emails_muted = lambda: self.muted
        module("frappe.email.doctype.email_account.email_account",
               EmailAccount=types.SimpleNamespace(find_default_outgoing=lambda: self.account))

    def types(self, **roles):
        self.frappe.tables["PLM ECO Type"] = [{"name": name} for name in roles]
        self.frappe.tables["PLM ECO Type Role"] = [
            {"parent": name, "parenttype": "PLM ECO Type", "role": role}
            for name, held in roles.items() for role in held]

    def users(self, *users):
        self.frappe.tables["User"] = list(users)
        self.frappe.tables["Has Role"] = [
            {"parent": u["name"], "parenttype": "User", "role": role} for u in users for role in u["roles"]]

    def result(self):
        return self.load("api.readiness").get_readiness()

    def check(self, key):
        return next(check for check in self.result() if check["key"] == key)

    def expect(self, key, status, words="", route=None):
        found = self.check(key)
        self.assertEqual((found["status"], found["route"]), (status, route), found["fix"])
        self.assertIn(words, found["fix"])


class TestReadiness(ReadinessTest):
    def test_a_ready_site_passes_every_check(self):
        result = self.result()
        self.assertEqual([c for c in result if c["status"] != PASS or c["route"]], [])
        self.assertEqual(len(result), 9)

    def test_only_an_administrator_may_ask(self):
        self.frappe.roles = ["System Manager"]
        self.result()
        self.frappe.roles = ["PLM Manager", "PLM Engineer"]
        with self.assertRaises(self.frappe.PermissionError):
            self.result()

    def test_versions(self):
        for app, version, words in (
                ("frappe", "16.59.9", "Frappe is version 16.59.9"), ("frappe", "17.0.0", "below 17"),
                ("erpnext", "15.90.0", "ERPNext is version 15.90.0")):
            with self.subTest(app=app, version=version):
                self.versions = {"frappe": "16.60.0", "erpnext": "16.0.0", app: version}
                self.expect("versions", FAIL, words)
        self.versions = {"frappe": "16.60.0-dev"}
        self.expect("versions", FAIL, "ERPNext is not installed")
        self.versions["erpnext"] = "16.0.0"
        self.expect("versions", PASS)

    def test_the_versions_are_those_of_the_package(self):
        text = (ROOT / "pyproject.toml").read_text()
        for app, (lowest, too_new) in readiness.VERSIONS.items():
            self.assertIn('%s = ">=%s,<%s.0.0"' % (app.lower(), lowest, too_new), text)

    def test_erpnext_setup(self):
        self.frappe.is_setup_complete = lambda: False
        self.expect("erpnext_setup", FAIL, "setup wizard")

    def test_workers(self):
        self.queues = ["short"]
        self.expect("workers", FAIL, "for: default, long.", "/desk/rq-worker")

    def test_scheduler(self):
        self.process = False
        self.expect("scheduler", WARNING, "process was not found")
        self.inactive = True
        self.expect("scheduler", FAIL, "scheduler is off", "/desk/system-settings")

    def test_mail_is_a_warning(self):
        self.account = None
        self.expect("mail", WARNING, "outgoing email account", "/desk/email-account")
        self.muted = True
        self.expect("mail", WARNING, "switched off")

    def test_master_data(self):
        self.frappe.tables.update({"Item Group": [], "UOM": []})
        self.expect("master_data", FAIL, "no Item Group, UOM yet", "/desk/item-group")

    def test_change_types(self):
        route = "/desk/plm-eco-type"
        self.types()
        self.expect("change_types", FAIL, "Add a change type", route)
        self.types(Design=[])
        self.expect("change_types", FAIL, "Design has no approver role", route)
        self.types(Design=["PLM Approver"], Quality=["PLM Quality Manager"])
        self.expect("change_types", WARNING, "Quality as PLM Quality Manager", route)

    def test_an_approver_must_be_enabled(self):
        self.users(user("eve@example.com", "PLM Engineer"), user("max@example.com", "PLM Manager"),
                   user("ann@example.com", "PLM Approver", enabled=0))
        self.expect("change_types", FAIL, "Nobody can approve", "/desk/plm-eco-type")
        self.expect("people", FAIL, "Nobody can approve", "/desk/user")

    def test_each_role_needs_a_user(self):
        self.users(user("ann@example.com", "PLM Approver"))
        self.expect("people", FAIL, "role PLM Engineer", "/desk/user")
        self.users(user("eve@example.com", "PLM Engineer"))
        self.expect("people", FAIL, "role PLM Manager", "/desk/user")

    def test_one_person_cannot_do_it_all(self):
        everything = ("PLM Engineer", "PLM Approver", "PLM Manager")
        self.users(user("eve@example.com", *everything))
        self.expect("people", FAIL, "release their own work", "/desk/user")
        self.users(user("eve@example.com", "PLM Engineer", "PLM Approver"), user("max@example.com", "PLM Manager"))
        self.expect("people", FAIL, "approve their own change", "/desk/user")
        self.users(user("eve@example.com", *everything), user("max@example.com", *everything))
        self.expect("people", PASS)

    def test_sync(self):
        self.frappe.tables["PLM BOM"] = [{"name": "B", "sync_status": "Failed"}]
        self.expect("sync", WARNING, "1 record did not", "/desk/plm-sync-log")
        self.frappe.tables["PLM Item Revision"] = [{"name": "A", "sync_status": "Failed"}]
        self.expect("sync", WARNING, "2 records did not", "/desk/plm-sync-log")
        self.frappe.singles["PLM Settings", "enable_release_sync"] = 0
        self.expect("sync", WARNING, "Release sync is off", "/desk/plm-settings")

    def test_a_broken_check_does_not_stop_the_others(self):
        def broken():
            raise RuntimeError("redis://secret@host")

        self.frappe.is_setup_complete = broken
        result = self.result()
        self.assertEqual([c["key"] for c in result if c["status"] != PASS], ["erpnext_setup"])
        self.assertNotIn("secret", str(result))
        self.assertEqual(len(self.errors), 1)

    def test_no_link_to_a_page_the_caller_may_not_open(self):
        self.account = None
        self.frappe.denied = {("Email Account", "read")}
        self.expect("mail", WARNING, "outgoing email account")

    def test_the_sample_change_type_does_not_count(self):
        self.types(Sample=["PLM Approver"])
        self.frappe.tables["PLM ECO Type"][0]["is_sample"] = 1
        self.expect("change_types", FAIL, "Add a change type", "/desk/plm-eco-type")

    def test_messages_are_sentences(self):
        self.frappe.tables["PLM ECO Type"] = []
        for check in self.result():
            self.assertRegex(check["fix"], re.compile(r"^[A-Z].*\.$", re.S))


if __name__ == "__main__":
    unittest.main()
