# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPLv3. See LICENSE.
"""Site-free tests for the role and permission matrix."""

import glob
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from chatnext_plm import permissions_matrix as pm  # noqa: E402


class TestMatrix(unittest.TestCase):
    def test_every_matrix_role_is_defined(self):
        used = set()
        for table in (pm.MATRIX, pm.PERMLEVEL1):
            for roles in table.values():
                used.update(roles)
        used.update(pm.STATE_RESTRICTED)
        used.update(pm.EXTRA_FILTERS)
        self.assertLessEqual(used, set(pm.ROLES))

    def test_flags_are_known(self):
        for table in (pm.MATRIX, pm.PERMLEVEL1):
            for dt, roles in table.items():
                for role, flags in roles.items():
                    self.assertLessEqual(set(flags), set(pm.PERM_FLAGS), (dt, role))

    def test_viewer_is_read_only(self):
        for dt in pm.MATRIX:
            for perm in ("write", "create", "delete"):
                self.assertFalse(pm.can([pm.VIEWER], dt, perm), (dt, perm))

    def test_supplier_only_sees_documents(self):
        for dt in pm.MATRIX:
            expected = dt == pm.DOCUMENT
            self.assertEqual(pm.can([pm.SUPPLIER], dt, "read"), expected, dt)
        self.assertFalse(pm.can([pm.SUPPLIER], pm.DOCUMENT, "write"))

    def test_only_privileged_roles_delete(self):
        deleters = {r for t in pm.MATRIX.values() for r, f in t.items() if "delete" in f}
        self.assertLessEqual(deleters, {pm.MANAGER, pm.ADMIN, pm.DOC_CONTROLLER})

    def test_sync_fields_writable_only_by_sync_roles(self):
        for dt in (pm.ITEM_REVISION, pm.BOM):
            writers = {r for r, f in pm.PERMLEVEL1[dt].items() if "write" in f}
            self.assertEqual(writers, set(pm.SYNC_WRITE_ROLES))
            self.assertFalse(pm.can([pm.ENGINEER], dt, "write", permlevel=1))

    def test_engineer_cannot_touch_sync_log_or_settings(self):
        self.assertFalse(pm.can([pm.ENGINEER], pm.SYNC_LOG, "read"))
        self.assertFalse(pm.can([pm.ENGINEER], pm.SETTINGS, "read"))

    def test_approvers_cannot_create_ecos(self):
        self.assertFalse(pm.can([pm.APPROVER], pm.ECO, "create"))
        self.assertTrue(pm.can([pm.APPROVER], pm.ECO, "write"))


class TestVisibility(unittest.TestCase):
    def test_viewer_sees_released_only(self):
        self.assertEqual(pm.visible_states([pm.VIEWER], pm.BOM), ("Released",))
        self.assertIn("`tabPLM BOM`.`state` in ('Released')",
                      pm.query_condition([pm.VIEWER], pm.BOM))

    def test_engineer_unrestricted(self):
        self.assertIsNone(pm.visible_states([pm.ENGINEER], pm.BOM))
        self.assertEqual(pm.query_condition([pm.ENGINEER], pm.BOM), "")

    def test_unrestricted_role_wins_over_viewer(self):
        self.assertIsNone(pm.visible_states([pm.VIEWER, pm.ENGINEER], pm.BOM))

    def test_no_read_role_sees_nothing(self):
        self.assertEqual(pm.query_condition([pm.SUPPLIER], pm.BOM), "1=0")
        self.assertEqual(pm.query_condition([], pm.BOM), "1=0")
        self.assertFalse(pm.record_visible([pm.SUPPLIER], pm.BOM, "Released"))

    def test_supplier_documents_need_flag_and_release(self):
        cond = pm.query_condition([pm.SUPPLIER], pm.DOCUMENT)
        self.assertIn("`state` in ('Released')", cond)
        self.assertIn("`external_visible` = '1'", cond)
        self.assertTrue(pm.record_visible([pm.SUPPLIER], pm.DOCUMENT, "Released", external_visible=1))
        self.assertFalse(pm.record_visible([pm.SUPPLIER], pm.DOCUMENT, "Released", external_visible=0))
        self.assertFalse(pm.record_visible([pm.SUPPLIER], pm.DOCUMENT, "Draft", external_visible=1))

    def test_roles_combine_as_union(self):
        # a user who also holds the Viewer role legitimately sees all Released documents
        self.assertTrue(pm.record_visible([pm.SUPPLIER, pm.VIEWER], pm.DOCUMENT, "Released", external_visible=0))
        self.assertFalse(pm.record_visible([pm.SUPPLIER, pm.VIEWER], pm.DOCUMENT, "Draft", external_visible=1))

    def test_quote_escapes(self):
        self.assertEqual(pm._quote("a'b"), "'a''b'")


class TestFixtures(unittest.TestCase):
    def test_hooks_fixture_lists_all_roles(self):
        import ast
        with open(os.path.join(ROOT, "chatnext_plm", "hooks.py")) as fh:
            tree = ast.parse(fh.read())
        fixtures = next(ast.literal_eval(n.value) for n in tree.body
                        if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "fixtures")
        role_fx = next(f for f in fixtures if f["dt"] == "Role")
        self.assertEqual(set(role_fx["filters"][0][2]), set(pm.ROLES))

    def test_role_fixture_matches_matrix(self):
        path = os.path.join(ROOT, "chatnext_plm", "fixtures", "role.json")
        with open(path) as fh:
            data = json.load(fh)
        self.assertEqual(data, pm.role_fixture())
        self.assertEqual({r["name"] for r in data}, set(pm.ROLES))

    def test_permission_rows_shape(self):
        rows = pm.permission_rows(pm.ITEM_REVISION)
        self.assertTrue(all(r["role"] in pm.ROLES or r["role"] == pm.SYSTEM_MANAGER for r in rows))
        self.assertEqual(rows, sorted(rows, key=lambda r: (r["permlevel"], r["role"])))
        self.assertEqual(pm.permission_rows("PLM BOM Line"), [])

    def test_doctype_json_permissions_match_matrix(self):
        """Every shipped PLM DocType JSON must carry exactly the matrix rows."""
        pattern = os.path.join(ROOT, "chatnext_plm", "chatnext_plm", "doctype", "*", "*.json")
        for path in glob.glob(pattern):
            with open(path) as fh:
                doc = json.load(fh)
            name = doc.get("name")
            if name in pm.CHILD_DOCTYPES or doc.get("istable"):
                self.assertFalse(doc.get("permissions"), path)
                continue
            if name not in pm.MATRIX:
                continue
            got = sorted(
                ({k: v for k, v in r.items() if k in ("role", "permlevel") or k in pm.PERM_FLAGS}
                 for r in doc.get("permissions", [])),
                key=lambda r: (r.get("permlevel", 0), r["role"]))
            for r in got:
                r.setdefault("permlevel", 0)
            self.assertEqual(got, pm.permission_rows(name), path)


if __name__ == "__main__":
    unittest.main()
