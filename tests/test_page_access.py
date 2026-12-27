# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Every page method refuses a caller without its role, and a record the caller may not open (#853)."""
import importlib
import inspect
import pkgutil
import sys
import types

from chatnext_plm import api
from tests.fake_frappe import FrappeTest, Row

# These answer everyone who is signed in, and only about the caller.
FOR_EVERYONE = {"common.get_my_home", "common.get_navigation", "common.get_user_name",
                "common.get_notifications", "common.mark_notifications_read", "counts.get_counts"}


class TestRoles(FrappeTest):
    def setUp(self):
        super().setUp()
        self.methods = {}

        def whitelist(*args, **kwargs):
            def note(function):
                self.methods["%s.%s" % (function.__module__.rsplit(".", 1)[-1], function.__name__)] = function
                return function
            return note
        self.frappe.whitelist = whitelist
        for module in pkgutil.iter_modules(api.__path__):
            loaded = importlib.import_module("chatnext_plm.api." + module.name)
            self.assertTrue(loaded)
        self.methods = {name: f for name, f in self.methods.items()
                        if f.__module__.startswith("chatnext_plm.api.")}

    def call(self, function):
        wanted = [p for p in inspect.signature(function).parameters.values() if p.default is p.empty]
        return function(*["X"] * len(wanted))

    def test_every_other_method_refuses_a_caller_without_a_role(self):
        self.assertGreater(len(self.methods), 60)
        self.assertLessEqual(FOR_EVERYONE, set(self.methods))
        for name, function in self.methods.items():
            if name not in FOR_EVERYONE:
                with self.subTest(name), self.assertRaisesRegex(self.frappe.PermissionError, "^(Not permitted)?$"):
                    self.call(function)


class TestRecords(FrappeTest):
    """The role opens the page; the record's own permission still decides."""

    CALLS = (
        ("engineer", "get_class_attributes", ("C1",), "PLM Part Class", "read"),
        ("engineer", "save_part", ("{}", "P-B"), "PLM Item Revision", "write"),
        ("engineer", "apply_bom_action", ("B1", "Submit"), "PLM BOM", "write"),
        ("engineer", "save_bom", ("P-B", "[]"), "PLM BOM", "write"),
        ("approver", "get_eco_review", ("E1",), "PLM ECO", "read"),
        ("manager", "reassign_approver", ("E1", "row1", "x@example.com"), "PLM ECO", "write"),
        ("manager", "get_release_preview", ("E1",), "PLM ECO", "read"),
        ("manager", "get_approvers", ("E1", "row1"), "PLM ECO", "read"),
    )

    def setUp(self):
        super().setUp()
        self.frappe.roles = ["PLM Manager"]
        self.frappe.parse_json = __import__("json").loads
        self.frappe.tables.update({
            "PLM Part Class": [{"name": "C1"}],
            "PLM Item Revision": [{"name": "P-B", "state": "Draft"}],
            "PLM BOM": [{"name": "B1", "item_revision": "P-B", "state": "Draft", "lines": []}],
            "PLM ECO": [{"name": "E1", "state": "In Approval", "approvals": [
                {"name": "row1", "decision": "Pending", "approver_role": "PLM Approver"}]}]})

    def test_a_record_the_caller_may_not_open_is_refused(self):
        for module, method, args, doctype, ptype in self.CALLS:
            self.frappe.denied = {(doctype, ptype)}
            with self.subTest(method), self.assertRaisesRegex(self.frappe.PermissionError, doctype):
                getattr(self.load("api." + module), method)(*args)
            self.assertEqual(self.frappe.saved, [])

    def test_a_filter_is_refused_where_a_name_is_expected(self):
        doccontrol = self.load("api.doccontrol")
        anything = ["like", "%"]
        for call in (lambda: doccontrol.get_release_document(anything),
                     lambda: doccontrol.search_released_parts("", anything),
                     lambda: doccontrol.search_draft_parts(anything),
                     lambda: doccontrol.get_share_preview(anything)):
            with self.assertRaisesRegex(self.frappe.ValidationError, "^Expected (a record name|text)$"):
                call()


class TestReassign(FrappeTest):
    """The person an approval is given to must be able to decide it."""

    def setUp(self):
        super().setUp()
        self.frappe.roles = ["PLM Manager"]
        self.frappe.tables.update({
            "roles": {"ann@example.com": ["PLM Approver"], "ben@example.com": ["PLM Engineer"]},
            "User": [{"name": "ann@example.com", "enabled": 1}, {"name": "ben@example.com", "enabled": 1}],
            "PLM ECO": [{"name": "E1", "state": "In Approval", "approvals": [
                {"name": "done", "decision": "Approved", "approver_role": "PLM Approver", "user": "old@example.com"},
                {"name": "open", "decision": "Pending", "approver_role": "PLM Approver", "user": "old@example.com"},
                {"name": "next", "decision": "Pending", "approver_role": "PLM Approver", "user": "old@example.com"}]}]})
        self.api = self.load("api.manager")

    def users(self):
        return [row["user"] for row in self.frappe.tables["PLM ECO"][0]["approvals"]]

    def test_the_named_row_changes_and_is_saved(self):
        self.api.reassign_approver("E1", "open", "ann@example.com")
        self.assertEqual(self.users(), ["old@example.com", "ann@example.com", "old@example.com"])
        self.assertEqual(self.frappe.saved, [("PLM ECO", "E1")])

    def test_someone_without_the_role_or_nobody_is_refused(self):
        for user in ("ben@example.com", ""):
            with self.subTest(user), self.assertRaisesRegex(
                    self.frappe.ValidationError, "must hold the role PLM Approver"):
                self.api.reassign_approver("E1", "open", user)
        self.assertEqual(self.users(), ["old@example.com"] * 3)
        self.assertEqual(self.frappe.saved, [])

    def test_a_decided_or_unknown_row_cannot_be_given_away(self):
        for row in ("done", "other"):
            for call in (lambda: self.api.reassign_approver("E1", row, "ann@example.com"),
                         lambda: self.api.get_approvers("E1", row)):
                with self.subTest(row), self.assertRaisesRegex(
                        self.frappe.ValidationError, "No such pending approval row"):
                    call()
        self.assertEqual(self.frappe.saved, [])


class TestDecide(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.roles = ["PLM Approver"]
        self.frappe.tables["PLM ECO"] = [{"name": "E1", "state": "In Approval", "owner": "ann@example.com", "approvals": [
            {"name": "row1", "decision": "Pending", "approver_role": "PLM Approver"}]}]
        self.api = self.load("api.approver")

    def test_a_decision_is_saved(self):
        self.assertEqual(self.api.decide("E1", "Approved")["state"], "Approved")
        self.assertEqual(self.frappe.saved, [("PLM ECO", "E1")])

    def test_rejecting_needs_a_reason(self):
        for comment in (None, "", "  "):
            with self.assertRaisesRegex(self.frappe.ValidationError, "Enter a comment"):
                self.api.decide("E1", "Rejected", comment)
        self.assertEqual(self.frappe.saved, [])


class TestCadDownload(FrappeTest):
    def test_the_file_is_not_kept_by_a_shared_cache_or_guessed_at(self):
        self.frappe.roles = ["PLM Engineer"]

        class Headers(dict):
            add = dict.__setitem__

        class Response:
            def __init__(self, *args, **kwargs):
                self.headers = Headers()
        wrappers = types.ModuleType("werkzeug.wrappers")
        wrappers.Response = Response
        sys.modules.update({"werkzeug": types.ModuleType("werkzeug"), "werkzeug.wrappers": wrappers})
        Headers.add = lambda self, name, value, **options: self.__setitem__(name, value)
        cad = self.load("api.cad")
        cad.cad_files.version_row = lambda document, version: (Row(name="D1"), Row(version=1, file="/private/files/a.stl"))
        cad._content = lambda doc, row: (3, [b"abc"], False)
        cad.download_log.record = lambda *args, **kwargs: None
        headers = cad.download_model("D1").headers
        self.assertEqual(headers["Cache-Control"], "private, no-store")
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
