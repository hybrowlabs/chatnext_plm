# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The PLM Settings button previews an adoption before anything is written."""
import json
import pathlib
import shutil
import subprocess
import unittest

SCRIPT = (pathlib.Path(__file__).resolve().parents[1]
          / "chatnext_plm/chatnext_plm/doctype/plm_settings/plm_settings.js")

HARNESS = r"""
const [script, scenario] = process.argv.slice(1);
const { roles = [], group, confirm = false, result = {} } = JSON.parse(scenario);
const out = { buttons: [], calls: [], messages: [] };
let handlers, action;
global.__ = (text, args = []) => args.reduce((t, a, i) => t.replace(`{${i}}`, a), text);
global.frappe = {
  ui: { form: { on: (doctype, h) => { handlers = h; } } },
  user: { has_role: (wanted) => wanted.some((r) => roles.includes(r)) },
  utils: { escape_html: (s) => s.replace(/</g, "&lt;") },
  prompt: (fields, done) => done({ item_group: group }),
  call: ({ args, callback }) => { out.calls.push(args); callback({ message: result }); },
  confirm: (message, yes) => { out.messages.push(message); if (confirm) yes(); },
  msgprint: ({ message }) => out.messages.push(message),
};
require(script);
handlers.refresh({ add_custom_button: (label, fn) => { out.buttons.push(label); if (label === "Adopt ERPNext Items") action = fn; } });
if (action) action();
console.log(JSON.stringify(out));
"""

FOUND = {"revisions": 2, "boms": 1, "skipped": 2, "skipped_rows": [
    {"doctype": "Item", "name": "<b>X", "reason": "variants are not supported yet"},
    {"doctype": "Item", "name": "OLD-1", "reason": "already managed by PLM"}]}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class TestAdoptButton(unittest.TestCase):
    def run_form(self, **scenario):
        scenario.setdefault("roles", ["PLM Manager"])
        scenario.setdefault("result", FOUND)
        out = subprocess.run(["node", "-e", HARNESS, str(SCRIPT), json.dumps(scenario)],
                             capture_output=True, text=True, check=True).stdout
        return json.loads(out)

    def test_only_adopting_roles_get_the_button(self):
        for role in ("PLM Manager", "PLM Administrator", "System Manager"):
            self.assertEqual(self.run_form(roles=[role])["buttons"],
                             ["Import from Spreadsheet", "Adopt ERPNext Items"], role)
        self.assertEqual(self.run_form(roles=["PLM Engineer"])["buttons"], [])

    def test_declining_the_preview_writes_nothing(self):
        out = self.run_form()
        self.assertEqual(out["calls"], [{"dry_run": 1}])
        self.assertIn("Part revisions: 2. BOMs: 1. Skipped: 2.", out["messages"][0])

    def test_confirming_runs_the_same_selection(self):
        out = self.run_form(confirm=True, group="Products")
        self.assertEqual(out["calls"], [{"item_group": "Products", "dry_run": 1},
                                        {"item_group": "Products", "dry_run": 0}])

    def test_nothing_to_adopt_asks_no_question(self):
        out = self.run_form(confirm=True, result=dict(FOUND, revisions=0, boms=0))
        self.assertEqual(out["calls"], [{"dry_run": 1}])
        self.assertEqual(len(out["messages"]), 1)

    def test_skip_reasons_are_listed_escaped(self):
        message = self.run_form()["messages"][0]
        self.assertIn("&lt;b>X: variants are not supported yet", message)
        self.assertNotIn("OLD-1", message)
