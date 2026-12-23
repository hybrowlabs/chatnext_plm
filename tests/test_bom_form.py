# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The BOM form shows the multi-level explosion and links to Where Used."""
import json
import pathlib
import shutil
import subprocess
import unittest

SCRIPT = (pathlib.Path(__file__).resolve().parents[1]
          / "chatnext_plm/chatnext_plm/doctype/plm_bom/plm_bom.js")

HARNESS = r"""
const [script, scenario] = process.argv.slice(1);
const { isNew = false, roles = [], rows = [] } = JSON.parse(scenario);
const seen = { buttons: [], calls: [], messages: [], routes: [] };
let handlers;
global.__ = (text) => text;
global.frappe = {
  ui: { form: { on: (doctype, h) => { seen.doctype = doctype; handlers = h; } } },
  user: { has_role: (wanted) => wanted.some((r) => roles.includes(r)) },
  utils: { escape_html: (s) => String(s).replace(/</g, "&lt;") },
  msgprint: (m) => seen.messages.push(m),
  set_route: (...args) => seen.routes.push(args),
  call: (opts) => { seen.calls.push([opts.method, opts.args]); return Promise.resolve({ message: rows }); },
};
const clicks = [];
const frm = {
  doc: { name: "BOM-P-A", item_revision: "P-A" }, is_new: () => isNew,
  add_custom_button: (label, fn) => { seen.buttons.push(label); clicks.push(fn); },
};
require(script);
handlers.refresh(frm);
Promise.all(clicks.map((fn) => fn())).then(() => console.log(JSON.stringify(seen)));
"""


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class TestBomForm(unittest.TestCase):
    def run_form(self, **scenario):
        out = subprocess.run(["node", "-e", HARNESS, str(SCRIPT), json.dumps(scenario)],
                             capture_output=True, text=True, check=True).stdout
        return json.loads(out)

    def test_explode_lists_every_level_escaped(self):
        rows = [{"component": "S-A", "level": 1, "qty": 2, "is_phantom": True},
                {"component": "<b>", "level": 2, "qty": 0.30000000000000004}]
        seen = self.run_form(roles=["PLM Engineer"], rows=rows)
        self.assertEqual(seen["doctype"], "PLM BOM")
        self.assertEqual(seen["calls"], [["chatnext_plm.chatnext_plm.doctype.plm_bom.plm_bom.explode",
                                          {"name": "BOM-P-A"}]])
        table = seen["messages"][0]["message"]
        self.assertIn("S-A (phantom)", table)
        self.assertIn("&lt;b>", table)
        self.assertIn(">0.3<", table)
        self.assertLess(table.index("S-A"), table.index("&lt;b>"))

    def test_where_used_opens_the_report_for_this_revision(self):
        seen = self.run_form(roles=["PLM Viewer"])
        self.assertEqual(seen["buttons"], ["Explode", "Where Used"])
        self.assertEqual(seen["routes"], [["query-report", "PLM Where Used", {"component": "P-A"}]])

    def test_buttons_follow_what_the_user_may_run(self):
        self.assertEqual(self.run_form(roles=["PLM Approver"])["buttons"], ["Explode"])
        self.assertEqual(self.run_form(isNew=True, roles=["PLM Manager"])["buttons"], [])


if __name__ == "__main__":
    unittest.main()
