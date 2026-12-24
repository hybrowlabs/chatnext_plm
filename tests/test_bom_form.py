# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The BOM form shows the multi-level explosion and links to Where Used."""
import json
import pathlib
import shutil
import subprocess
import unittest

from chatnext_plm.logic import revision as rev

ACTIONS = [("Submit for Review", "In Review"), ("Release", "Released"), ("Return to Draft", "Draft"),
           ("Cancel BOM", "Cancelled"), ("Make Obsolete", "Obsolete")]

SCRIPT = (pathlib.Path(__file__).resolve().parents[1]
          / "chatnext_plm/chatnext_plm/doctype/plm_bom/plm_bom.js")

HARNESS = r"""
const [script, scenario] = process.argv.slice(1);
const { isNew = false, roles = [], rows = [], state, canWrite = false, dirty = false,
  click, previous = null, previousBom = null } = JSON.parse(scenario);
const seen = { buttons: [], calls: [], messages: [], routes: [] };
let handlers;
global.__ = (text) => text;
global.frappe = {
  ui: { form: { on: (doctype, h) => { seen.doctype = doctype; handlers = h; } } },
  user: { has_role: (wanted) => wanted.some((r) => roles.includes(r)) },
  utils: { escape_html: (s) => String(s).replace(/</g, "&lt;") },
  model: { can_write: () => canWrite },
  confirm: (text, yes) => { seen.confirmed = true; return yes(); },
  throw: (text) => { throw new Error(text); },
  msgprint: (m) => seen.messages.push(m),
  set_route: (...args) => seen.routes.push(args),
  db: { get_value: (doctype, filters) => {
    const value = doctype === "PLM Item Revision"
      ? (filters === "P-A" ? { previous_revision: previous } : {})
      : (filters.item_revision === previous && previousBom ? { name: previousBom } : {});
    return Promise.resolve({ message: value });
  } },
  call: (opts) => { seen.calls.push([opts.method, opts.args]); return Promise.resolve({ message: rows }); },
};
const clicks = [];
const frm = {
  doc: { name: "BOM-P-A", item_revision: "P-A", state }, is_new: () => isNew, is_dirty: () => dirty,
  reload_doc: () => { seen.reloaded = true; },
  add_custom_button: (label, fn) => { seen.buttons.push(label); clicks.push(fn); },
};
require(script);
handlers.refresh(frm);
const run = click ? [clicks[seen.buttons.indexOf(click)]] : clicks;
Promise.resolve()
  .then(() => Promise.all(run.map((fn) => fn())))
  .catch((error) => { seen.error = error.message; })
  .then(() => console.log(JSON.stringify(seen)));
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
        seen = self.run_form(roles=["PLM Viewer"], click="Where Used")
        self.assertEqual(seen["buttons"], ["Explode", "Where Used", "Compare with Previous"])
        self.assertEqual(seen["routes"], [["query-report", "PLM Where Used", {"component": "P-A"}]])

    def test_compare_opens_the_report_with_both_boms(self):
        seen = self.run_form(roles=["PLM Viewer"], click="Compare with Previous",
                             previous="P-0", previousBom="BOM-P-0")
        self.assertEqual(seen["routes"], [["query-report", "PLM BOM Compare",
                                           {"bom_a": "BOM-P-0", "bom_b": "BOM-P-A"}]])

    def test_compare_says_when_there_is_nothing_to_compare(self):
        for scenario in ({}, {"previous": "P-0"}):
            seen = self.run_form(roles=["PLM Viewer"], click="Compare with Previous", **scenario)
            self.assertEqual(seen["routes"], [], scenario)
            self.assertIn("no BOM", seen["messages"][0])

    def test_buttons_follow_what_the_user_may_run(self):
        self.assertEqual(self.run_form(roles=["PLM Approver"])["buttons"], ["Explode"])
        self.assertEqual(self.run_form(isNew=True, roles=["PLM Manager"])["buttons"], [])

    def test_state_buttons_match_the_lifecycle_rules(self):
        for state in rev.STATES:
            for role in ("PLM Engineer", "PLM Manager", "PLM Approver", "PLM Viewer"):
                wanted = {label for label, target in ACTIONS
                          if rev.can_transition(state, target) and rev.role_may_transition(state, target, [role])}
                seen = self.run_form(state=state, roles=[role], canWrite=True, click="none")
                self.assertEqual(set(seen["buttons"]) - {"Explode", "Where Used", "Compare with Previous"}, wanted, (state, role))

    def test_no_state_buttons_without_write_access(self):
        seen = self.run_form(state="Draft", roles=["PLM Engineer"], click="none")
        self.assertEqual(seen["buttons"], ["Explode", "Where Used", "Compare with Previous"])

    def test_state_button_saves_the_new_state_and_reloads(self):
        seen = self.run_form(state="In Review", roles=["PLM Manager"], canWrite=True, click="Release")
        self.assertTrue(seen["confirmed"])
        self.assertTrue(seen["reloaded"])
        self.assertEqual(seen["calls"], [["frappe.client.set_value", {
            "doctype": "PLM BOM", "name": "BOM-P-A", "fieldname": "state", "value": "Released"}]])

    def test_unsaved_edits_are_not_thrown_away(self):
        seen = self.run_form(state="Draft", roles=["PLM Engineer"], canWrite=True, dirty=True,
                             click="Submit for Review")
        self.assertIn("Save", seen["error"])
        self.assertEqual(seen["calls"], [])


if __name__ == "__main__":
    unittest.main()
