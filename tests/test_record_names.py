# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""A method that writes refuses a filter where a record name is expected (#830).

``frappe.get_doc`` takes a dict as a filter and loads the first match, so the write would go
to a record the caller never named.
"""
import ast
import types
from unittest import mock

from tests.fake_frappe import FrappeTest
from tests.test_http_methods import READING, ROOT, whitelisted

#: Arguments that name a record, in any method that writes.
NAMES = {"approval_row", "cad_file", "document", "eco", "item_group", "item_revision", "name", "row", "share",
         "source", "task", "user"}
#: Arguments that name none. A new argument must be added to one of the two.
OTHERS = {"action", "comment", "computer", "decision", "decisions", "dismiss", "disposition", "doc_type",
          "doctype", "dry_run", "eco_type", "effective_date", "file_url", "files", "folder",
          "include_subgroups", "item_groups", "limit", "lines", "manifest_json", "message", "modified",
          "notes", "on", "part_number_series", "people", "profile", "quantity", "reason", "request_id", "step",
          "submit", "title", "usage", "values"}
VALID = {"action": "Submit", "decision": "Approved", "decisions": [{"row": "X"}],
         "doctype": "PLM Item Revision", "lines": [], "values": {}}
FILTER = {"name": ["!=", ""]}


def writing_functions():
    """{dotted path: argument names} of the functions; document methods get their record from Frappe."""
    found = {}
    for path in set(whitelisted()) - READING:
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
            "frappe.utils.background_jobs")}
        modules["frappe.model.document"].Document = object
        modules["frappe.model.naming"].make_autoname = modules["frappe.model.workflow"].apply_workflow = self.touched
        modules["frappe.utils.background_jobs"].is_job_enqueued = lambda job_id: False
        patch = mock.patch.dict("sys.modules", modules)
        patch.start()
        self.addCleanup(patch.stop)

    def touched(self, *args, **kwargs):
        raise AssertionError("reached the database with %r" % (args,))

    def test_every_argument_is_known(self):
        found = writing_functions()
        self.assertGreater(len(found), 25)
        self.assertEqual({a for args in found.values() for a in args} - NAMES - OTHERS, set())

    def test_a_filter_is_refused_before_anything_is_read(self):
        for path, args in writing_functions().items():
            module, name = path.rsplit(".", 1)
            for wrong in NAMES & set(args):
                values = {a: FILTER if a == wrong else VALID.get(a, "X" if a in NAMES else 1) for a in args}
                with self.subTest(method=path, argument=wrong), \
                        self.assertRaisesRegex(self.frappe.ValidationError, "Expected a record name"):
                    getattr(self.load(module.split(".", 1)[1]), name)(**values)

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
