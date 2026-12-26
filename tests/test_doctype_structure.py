# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Structural validation of every DocType JSON and controller in the app.

Runs without a bench: checks keys, field uniqueness, link targets, naming of the
controller class and that every referenced role is a PLM role or a stock one.
"""
import ast
import json
import pathlib
import re
import unittest

APP = pathlib.Path(__file__).resolve().parent.parent / "chatnext_plm"
DOCTYPE_DIR = APP / "chatnext_plm" / "doctype"

# DocTypes and roles that Frappe/ERPNext provide.
EXTERNAL_DOCTYPES = {
    "User", "Role", "Item", "Item Group", "UOM", "BOM", "Work Order", "Bin",
    "Stock Ledger Entry", "File", "Company", "Warehouse", "Supplier", "Workflow",
    "Stock Entry", "Item Price", "Customer", "Employee", "DocType", "Comment",
    "Quality Inspection", "Quality Procedure", "Quality Action", "Purchase Order",
}
# PLM DocTypes specified in docs/02 and still being built; links to them are allowed.
PLANNED_DOCTYPES = {"PLM Item Revision", "PLM BOM", "PLM Sync Log", "PLM Settings"}
STOCK_ROLES = {"System Manager", "All", "Guest", "Administrator", "Stock Manager",
               "Stock User", "Manufacturing Manager", "Manufacturing User",
               "Quality Manager", "Purchase Manager", "Purchase User", "Item Manager"}
LINK_TYPES = {"Link", "Table", "Table MultiSelect"}
LAYOUT_TYPES = {"Section Break", "Column Break", "Tab Break", "HTML"}


def _doctypes():
    out = {}
    for path in sorted(DOCTYPE_DIR.glob("*/*.json")):
        out[path.stem] = (path, json.loads(path.read_text()))
    return out


class TestDoctypeStructure(unittest.TestCase):
    def setUp(self):
        self.dts = _doctypes()
        self.names = {d["name"] for _, d in self.dts.values()}

    def test_required_keys_and_folder_name(self):
        for stem, (path, d) in self.dts.items():
            self.assertEqual(d["doctype"], "DocType", path)
            self.assertEqual(d["module"], "Chatnext PLM", path)
            self.assertEqual(re.sub(r"[ -]", "_", d["name"]).lower(), stem, path)
            self.assertEqual(d["field_order"], [f["fieldname"] for f in d["fields"]], path)

    def test_fieldnames_unique_and_typed(self):
        for _, (path, d) in self.dts.items():
            seen = set()
            for f in d["fields"]:
                self.assertNotIn(f["fieldname"], seen, (path, f["fieldname"]))
                seen.add(f["fieldname"])
                self.assertTrue(f.get("fieldtype"), (path, f["fieldname"]))

    def test_link_targets_exist(self):
        for _, (path, d) in self.dts.items():
            for f in d["fields"]:
                if f["fieldtype"] in LINK_TYPES:
                    target = f.get("options")
                    self.assertTrue(target, (path, f["fieldname"]))
                    self.assertIn(target, self.names | EXTERNAL_DOCTYPES | PLANNED_DOCTYPES, (path, f["fieldname"]))
                if f["fieldtype"] == "Select":
                    self.assertTrue(f.get("options"), (path, f["fieldname"]))

    def test_child_tables_are_istable(self):
        for _, (path, d) in self.dts.items():
            for f in d["fields"]:
                if f["fieldtype"] in ("Table", "Table MultiSelect"):
                    child = next((x for _, x in self.dts.values() if x["name"] == f["options"]), None)
                    if child is not None:
                        self.assertEqual(child.get("istable"), 1, (path, f["options"]))

    def test_permission_roles_are_known(self):
        for _, (path, d) in self.dts.items():
            if d.get("istable"):
                self.assertFalse(d.get("permissions"), path)
                continue
            self.assertTrue(d.get("permissions"), path)
            for p in d["permissions"]:
                role = p["role"]
                self.assertTrue(role.startswith("PLM ") or role in STOCK_ROLES, (path, role))

    def test_controllers_compile_and_name_class(self):
        for stem, (path, d) in self.dts.items():
            py = path.with_suffix(".py")
            self.assertTrue(py.exists(), py)
            tree = ast.parse(py.read_text())
            expected = re.sub(r"[ -]", "", d["name"])
            classes = [n.name for n in tree.body if isinstance(n, ast.ClassDef)]
            self.assertIn(expected, classes, py)
            self.assertTrue((path.parent / "__init__.py").exists(), path)


if __name__ == "__main__":
    unittest.main()
