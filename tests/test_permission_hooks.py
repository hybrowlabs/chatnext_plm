# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""permissions.py exercised against a stub ``frappe`` (no site needed)."""
import ast
import importlib
import os
import sys
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load(roles, user="u@example.com"):
    fr = types.ModuleType("frappe")
    fr.session = types.SimpleNamespace(user=user)
    fr.get_roles = lambda u=None: list(roles)
    fr.db = types.SimpleNamespace(escape=lambda v: "'%s'" % str(v).replace("'", "''"))
    fr._ = lambda s: s
    fr.whitelist = lambda *a, **k: (lambda fn: fn)
    fr.get_hooks = lambda name: []
    sys.modules["frappe"] = fr
    sys.modules.pop("chatnext_plm.extensions", None)
    vars(importlib.import_module("chatnext_plm")).pop("extensions", None)
    sys.modules.pop("chatnext_plm.permissions", None)
    return importlib.import_module("chatnext_plm.permissions")


class Doc(dict):
    def __init__(self, new=False, **kw):
        super().__init__(**kw)
        self._new = new

    def is_new(self):
        return self._new


class TestPermissionHooks(unittest.TestCase):
    def tearDown(self):
        sys.modules.pop("frappe", None)
        sys.modules.pop("chatnext_plm.permissions", None)

    def test_viewer_conditions(self):
        p = _load(["PLM Viewer"])
        self.assertIn("'Released'", p.bom_query())
        self.assertIn("'Approved'", p.eco_query())

    def test_engineer_unrestricted(self):
        p = _load(["PLM Engineer"])
        self.assertEqual(p.bom_query(), "")
        self.assertTrue(p.bom_has_permission(Doc(state="Draft"), "read"))

    def test_viewer_cannot_open_draft(self):
        p = _load(["PLM Viewer"])
        self.assertFalse(p.item_revision_has_permission(Doc(state="Draft"), "read"))
        self.assertTrue(p.item_revision_has_permission(Doc(state="Released"), "read"))

    def test_supplier_cannot_read_documents_directly(self):
        p = _load(["PLM Supplier"])
        self.assertEqual(p.document_query(), "1=0")
        self.assertFalse(p.document_has_permission(Doc(state="Released", external_visible=1), "read"))

    def test_internal_reader_with_supplier_role_keeps_their_access(self):
        p = _load(["PLM Supplier", "PLM Engineer"])
        self.assertEqual(p.document_query(), "")
        self.assertTrue(p.document_has_permission(Doc(name="DOC-2", state="Draft")))

    def test_administrator_bypass_only_for_administrator(self):
        p = _load([], user="Administrator")
        self.assertEqual(p.bom_query(), "")
        p = _load(["Unrelated Role"])
        self.assertEqual(p.bom_query(), "1=0")

    def test_system_manager_sees_what_the_plm_manager_sees(self):
        p = _load(["System Manager"])
        self.assertEqual(p.bom_query(), "")
        self.assertTrue(p.bom_has_permission(Doc(name="BOM-1", state="Draft")))
        self.assertEqual(p.document_query(), "")

    def test_hooks_registered_and_defined(self):
        with open(os.path.join(ROOT, "chatnext_plm", "hooks.py")) as fh:
            tree = ast.parse(fh.read())
        env = {n.targets[0].id: ast.literal_eval(n.value) for n in tree.body
               if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)}
        with open(os.path.join(ROOT, "chatnext_plm", "permissions.py")) as fh:
            funcs = {n.name for n in ast.parse(fh.read()).body if isinstance(n, ast.FunctionDef)}
        for dt in ("PLM Item Revision", "PLM BOM", "PLM Document", "PLM ECO"):
            for hook in ("permission_query_conditions", "has_permission"):
                path = env[hook][dt]
                self.assertTrue(path.startswith("chatnext_plm.permissions."))
                self.assertIn(path.rsplit(".", 1)[1], funcs)


if __name__ == "__main__":
    unittest.main()
