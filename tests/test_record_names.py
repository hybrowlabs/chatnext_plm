# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""A method refuses a filter where a record name is expected (#830, #832).

``frappe.get_doc`` takes a dict as a filter and loads the first match, so the caller would read or
change a record they never named.
"""
import ast
import types
from unittest import mock

from tests.fake_frappe import FrappeTest
from tests.test_http_methods import ROOT, whitelisted

#: Arguments that name a record, in any whitelisted function.
NAMES = {"approval_row", "bom_a", "bom_b", "cad_file", "chosen", "document", "eco", "item_group",
         "item_revision", "name", "new", "old", "part_class", "part_number", "row", "series", "share", "source",
         "task", "user"}
#: What a caller typed.
TEXTS = {"text", "txt"}
#: Arguments that name none. A new argument must be added to one of the three.
OTHERS = {"action", "addin_version", "comment", "computer", "days", "decision", "decisions", "dismiss",
          "disposition", "doc_type", "doctype", "dry_run", "eco_type", "effective_date", "file_url", "files",
          "filters", "folder", "include_subgroups", "item_groups", "limit", "lines", "manifest_json",
          "message", "min_days", "mode", "modified", "notes", "on", "page", "page_len", "part_number_series",
          "people", "profile", "qty", "quantity", "reason", "request_id", "searchfield", "stamp", "start",
          "step", "submit", "title", "usage", "values", "version"}
VALID = {"action": "Submit", "decision": "Approved", "decisions": [{"row": "X"}],
         "doctype": "PLM Item Revision", "lines": [], "values": {}}
#: An empty one is not "left out".
FILTERS = ({"name": ["!=", ""]}, ["!=", ""], {}, [])


def functions():
    """{dotted path: argument names} of the functions; document methods get their record from Frappe."""
    found = {}
    for path in whitelisted():
        module, name = path.rsplit(".", 1)
        tree = ast.parse((ROOT / (module.replace(".", "/") + ".py")).read_text())
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name == name:
                found[path] = [a.arg for a in node.args.args]
    return found


class TestRecordNames(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.roles = ["System Manager", "PLM Administrator", "PLM Manager"]
        self.frappe.local = types.SimpleNamespace(response={})
        self.frappe.singles["PLM CAD Settings", "enabled"] = 1
        self.frappe.get_doc = self.frappe.new_doc = self.touched
        self.frappe.db.get_value = self.frappe.db.set_value = self.touched
        self.frappe.get_all = self.frappe.get_list = self.touched
        modules = {name: types.ModuleType(name) for name in (
            "frappe.model", "frappe.model.document", "frappe.model.naming", "frappe.model.workflow",
            "frappe.utils.background_jobs", "werkzeug", "werkzeug.wrappers")}
        modules["werkzeug.wrappers"].Response = object
        modules["frappe.model.document"].Document = object
        modules["frappe.model.naming"].make_autoname = modules["frappe.model.workflow"].apply_workflow = self.touched
        modules["frappe.model.workflow"].get_transitions = self.touched
        modules["frappe.utils.background_jobs"].is_job_enqueued = lambda job_id: False
        patch = mock.patch.dict("sys.modules", modules)
        patch.start()
        self.addCleanup(patch.stop)

    def touched(self, *args, **kwargs):
        raise AssertionError("reached the database with %r" % (args,))

    def test_every_argument_is_known(self):
        found = functions()
        self.assertGreater(len(found), 100)
        self.assertEqual({a for args in found.values() for a in args} - NAMES - TEXTS - OTHERS, set())

    def test_a_filter_is_refused_before_anything_is_read(self):
        self.assert_refused(NAMES, FILTERS, "Expected a record name")

    def test_a_search_for_what_is_not_text_is_refused(self):
        self.frappe.get_all = lambda *args, **kwargs: []
        self.assert_refused(TEXTS, ({"a": 1}, ["x"], [], 5), "Expected text")

    def assert_refused(self, arguments, wrong_values, message):
        for path, args in functions().items():
            module, name = path.rsplit(".", 1)
            for argument in arguments & set(args):
                values = {a: VALID.get(a, "X" if a in NAMES | TEXTS else 1) for a in args}
                method = getattr(self.load(module.split(".", 1)[1]), name)
                for wrong in wrong_values:
                    with self.subTest(method=path, argument=argument, wrong=wrong), \
                            self.assertRaisesRegex(self.frappe.ValidationError, message):
                        method(**dict(values, **{argument: wrong}))

    def test_a_reason_that_is_not_text_is_no_reason(self):
        reject = self.load("chatnext_plm.doctype.plm_ecr.plm_ecr").reject
        for reason in (["x"], {"a": 1}, 5, "  ", None):
            with self.subTest(reason=reason), \
                    self.assertRaisesRegex(self.frappe.ValidationError, "Give a reason"):
                reject("ECR-1", reason)

    def test_adoption_refuses_what_is_not_a_number(self):
        adopt = self.load("integration.adopt").adopt_existing
        for wrong in ({"dry_run": "yes"}, {"limit": "many"}, {"limit": [5]}):
            with self.subTest(wrong), \
                    self.assertRaisesRegex(self.frappe.ValidationError, "Expected a whole number"):
                adopt(**wrong)
