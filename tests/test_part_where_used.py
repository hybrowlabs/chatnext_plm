# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Where Used is reachable from the part's form, so bought-in parts have it too."""
import json
import pathlib
import shutil
import subprocess
import unittest

DOCTYPES = pathlib.Path(__file__).resolve().parents[1] / "chatnext_plm/chatnext_plm/doctype"
REPORT = DOCTYPES.parent / "report/plm_where_used/plm_where_used.json"
SCRIPT = DOCTYPES / "plm_item_revision/plm_item_revision.js"

HARNESS = r"""
const [script, roles] = process.argv.slice(1);
const seen = { buttons: [], routes: [] };
let handlers;
global.__ = (text) => text;
global.frappe = {
  ui: { form: { on: (doctype, h) => { handlers = h; } } },
  user: { has_role: (wanted) => wanted.some((r) => JSON.parse(roles).includes(r)) },
  model: { can_create: () => false },
  set_route: (...args) => seen.routes.push(args),
};
const buttons = {};
const frm = {
  doc: { name: "P-A", part_number: "P", state: "Draft" }, is_new: () => false,
  add_custom_button: (label, fn) => { seen.buttons.push(label); buttons[label] = fn; },
};
require(script);
handlers.refresh(frm);
if (buttons["Where Used"]) buttons["Where Used"]();
console.log(JSON.stringify(seen));
"""


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class TestWhereUsedFromThePart(unittest.TestCase):
    def run_form(self, role):
        out = subprocess.run(["node", "-e", HARNESS, str(SCRIPT), json.dumps([role])],
                             capture_output=True, text=True, check=True).stdout
        return json.loads(out)

    def test_every_report_role_can_open_it_for_this_part(self):
        for row in json.loads(REPORT.read_text())["roles"]:
            seen = self.run_form(row["role"])
            self.assertEqual(seen["routes"], [["query-report", "PLM Where Used", {"component": "P-A"}]], row)

    def test_other_roles_are_not_offered_it(self):
        self.assertNotIn("Where Used", self.run_form("PLM Approver")["buttons"])


if __name__ == "__main__":
    unittest.main()
