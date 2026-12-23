# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
import ast
import json
import pathlib
import unittest

REPORTS = pathlib.Path(__file__).resolve().parent.parent / "chatnext_plm" / "chatnext_plm" / "report"


class TestReports(unittest.TestCase):
    def test_script_reports(self):
        files = sorted(REPORTS.glob("*/*.json"))
        self.assertGreaterEqual(len(files), 2)
        for path in files:
            d = json.loads(path.read_text())
            self.assertEqual(d["doctype"], "Report", path)
            self.assertEqual(d["report_type"], "Script Report", path)
            self.assertEqual(d["module"], "Chatnext PLM", path)
            self.assertEqual(d["name"].lower().replace(" ", "_"), path.stem, path)
            self.assertTrue(d["roles"], path)
            for f in d.get("filters", []):
                self.assertTrue(f["fieldname"] and f["fieldtype"], path)
            funcs = {n.name for n in ast.parse(path.with_suffix(".py").read_text()).body if isinstance(n, ast.FunctionDef)}
            self.assertIn("execute", funcs, path)


if __name__ == "__main__":
    unittest.main()
