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
const { roles = [], groups, confirm = false, result = {} } = JSON.parse(scenario);
const out = { buttons: [], calls: [], messages: [], routes: [], downloads: [] };
let handlers, action;
global.__ = (text, args = []) => args.reduce((t, a, i) => t.replace(`{${i}}`, a), text);
global.frappe = {
  set_route: (...parts) => out.routes.push(parts),
  ui: {
    Dialog: class {
      constructor({ title, fields }) { out.messages.push(title + fields[0].options); }
      set_primary_action(label, run) { this.adopt = run; }
      set_secondary_action_label() {}
      set_secondary_action(run) { this.download = run; }
      show() { if (this.download) this.download(); if (confirm && this.adopt) this.adopt(); }
      hide() {}
    },
    form: { on: (doctype, h) => { handlers = h; } } },
  user: { has_role: (wanted) => wanted.some((r) => roles.includes(r)) },
  utils: { escape_html: (s) => s.replace(/</g, "&lt;") },
  prompt: (fields, done) => done({ item_groups: groups, include_subgroups: 1 }),
  call: ({ method, args, callback }) => {
    out.calls.push([method.split(".").pop(), args]);
    callback({ message: method.endsWith("start") ? "ADOPT-1" : result });
  },
};
global.open_url_post = (url, args) => out.downloads.push([url, args]);
require(script);
handlers.refresh({ add_custom_button: (label, fn, menu) => { if (!menu) { out.buttons.push(label); action = fn; } } });
if (action) action();
console.log(JSON.stringify(out));
"""

FOUND = {"revisions": 2, "boms": 1, "skipped": 2,
         "reasons": [{"reason": "Already managed by PLM", "count": 1}, {"reason": "Template or variant Item", "count": 1}],
         "skipped_rows": [{"doctype": "Item", "name": "<b>X", "reason": "variants are not supported yet"}]}
ALL = {"item_groups": [], "include_subgroups": 1}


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
            self.assertEqual(self.run_form(roles=[role])["buttons"], ["Adopt ERPNext Items"], role)
        self.assertEqual(self.run_form(roles=["PLM Engineer"])["buttons"], [])

    def test_declining_the_preview_starts_nothing(self):
        out = self.run_form()
        self.assertEqual(out["calls"], [["preview", ALL]])
        self.assertIn("Parts: 2. BOMs: 1. Skipped: 2.", out["messages"][0])
        self.assertIn("Template or variant Item: 1", out["messages"][0])

    def test_confirming_starts_the_same_selection_and_opens_the_run(self):
        out = self.run_form(confirm=True, groups=["Products", "Raw"])
        selection = dict(ALL, item_groups=["Products", "Raw"])
        self.assertEqual(out["calls"], [["preview", selection], ["start", selection]])
        self.assertEqual(out["routes"], [["Form", "PLM Adoption Run", "ADOPT-1"]])

    def test_nothing_to_adopt_cannot_be_started(self):
        out = self.run_form(confirm=True, result=dict(FOUND, revisions=0, boms=0))
        self.assertEqual(out["calls"], [["preview", ALL]])
        self.assertIn("Nothing to adopt", out["messages"][0])

    def test_skipped_records_are_listed_escaped_and_can_be_downloaded(self):
        out = self.run_form(groups=["Raw"])
        self.assertIn("&lt;b>X: variants are not supported yet", out["messages"][0])
        self.assertEqual(out["downloads"], [
            ["/api/method/chatnext_plm.integration.adoption_run.download_skipped", dict(ALL, item_groups=["Raw"])]])
        self.assertEqual(self.run_form(result=dict(FOUND, skipped=0))["downloads"], [])
