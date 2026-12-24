# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""A part or BOM whose ERPNext sync failed offers Retry to those who may use it."""

import json
import pathlib
import shutil
import subprocess
import unittest

from chatnext_plm import hooks

APP = pathlib.Path(__file__).resolve().parent.parent / "chatnext_plm"
DOCTYPES = ("PLM Item Revision", "PLM BOM")

# Loads the script with a stubbed desk, runs refresh for one DocType and clicks what it added.
HARNESS = r"""
const [script, scenario] = process.argv.slice(1);
// The desk puts a headline without any tag in as plain text, so entities would show literally.
const shown = (h) => /<[a-z][^>]*>/i.test(h)
  ? h.replace(/<[^>]*>/g, "").replace(/&lt;/g, "<").replace(/&gt;/g, ">") : h;
const { doctype, status, state, dirty = false, roles = [], loads = 1 } = JSON.parse(scenario);
const seen = { buttons: [], calls: [], headlines: [], messages: [], reloads: 0 };
const handlers = {};
global.__ = (text, args) => text.replace("{0}", args ? args[0] : "");
global.frappe = {
  ui: { form: { on: (dt, h) => { (handlers[dt] ||= []).push(h); } } },
  utils: { escape_html: (s) => s.replace(/</g, "&lt;") },
  msgprint: (m) => seen.messages.push(m),
  user: { has_role: (wanted) => wanted.some((r) => roles.includes(r)) },
  call: (opts) => { seen.calls.push([opts.method, opts.args]); return Promise.resolve({}); },
};
const clicks = [];
const frm = {
  doctype, fields_dict: {}, set_query: () => {}, set_df_property: () => {}, doc: { name: "X-1", state, sync_status: status, sync_error: "No <group>" },
  is_new: () => false, is_dirty: () => dirty,
  reload_doc: () => { seen.reloads += 1; },
  dashboard: { set_headline: (h) => seen.headlines.push(shown(h)) },
  add_custom_button: (label, fn) => { seen.buttons.push(label); clicks.push(fn); },
};
// The desk evaluates a hooked script again for each DocType it is hooked on.
const source = require("fs").readFileSync(script, "utf8");
for (let i = 0; i < loads; i++) new Function(source)();
handlers[doctype].forEach((h) => h.refresh(frm));
Promise.all(clicks.map((fn) => fn())).then(() => console.log(JSON.stringify(seen)));
"""


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class TestSyncForm(unittest.TestCase):
    def run_form(self, script=None, **scenario):
        script = APP / (script or hooks.doctype_js[scenario["doctype"]])
        out = subprocess.run(["node", "-e", HARNESS, str(script), json.dumps(scenario)],
                             capture_output=True, text=True, check=True).stdout
        return json.loads(out)

    def test_manager_retries_a_failed_sync(self):
        for doctype in DOCTYPES:
            seen = self.run_form(doctype=doctype, status="Failed", roles=["PLM Manager"])
            self.assertEqual(seen["buttons"], ["Retry Sync"], doctype)
            self.assertEqual(seen["calls"], [["chatnext_plm.sync_jobs.retry_sync",
                                              {"doctype": doctype, "name": "X-1"}]])
            self.assertEqual(seen["reloads"], 1)

    def test_manager_syncs_a_release_that_was_never_sent(self):
        for doctype in DOCTYPES:
            seen = self.run_form(doctype=doctype, status="Not Synced", state="Released",
                                 roles=["PLM Manager"])
            self.assertEqual(seen["buttons"], ["Sync to ERPNext"], doctype)
            self.assertEqual(seen["calls"], [["chatnext_plm.sync_jobs.retry_sync",
                                              {"doctype": doctype, "name": "X-1"}]])

    def test_no_button_where_the_server_would_refuse(self):
        for scenario in ({"status": "Synced", "roles": ["PLM Manager"]},
                         {"status": "Failed", "roles": ["PLM Engineer"]},
                         {"status": "Not Synced", "state": "Draft", "roles": ["PLM Manager"]}):
            self.assertEqual(self.run_form(doctype="PLM BOM", **scenario)["buttons"], [], scenario)

    def test_unsaved_changes_are_not_thrown_away(self):
        seen = self.run_form(doctype="PLM BOM", status="Failed", roles=["PLM Manager"], dirty=True)
        self.assertEqual((seen["calls"], seen["reloads"]), ([], 0))
        self.assertIn("Save", seen["messages"][0])

    def test_bom_shows_why_it_failed(self):
        # The part form already has its own headline.
        for doctype, expected in (("PLM BOM", ["Sync failed: No <group>"]), ("PLM Item Revision", [])):
            self.assertEqual(self.run_form(doctype=doctype, status="Failed")["headlines"], expected)

    def test_visiting_both_forms_does_not_double_up(self):
        seen = self.run_form(doctype="PLM BOM", status="Failed", roles=["PLM Manager"], loads=2)
        self.assertEqual((len(seen["headlines"]), len(seen["buttons"])), (1, 1))

    def test_part_shows_why_it_failed(self):
        script = "chatnext_plm/doctype/plm_item_revision/plm_item_revision.js"
        seen = self.run_form(script, doctype="PLM Item Revision", status="Failed")
        self.assertEqual(seen["headlines"], ["Sync failed: No <group>"])


if __name__ == "__main__":
    unittest.main()
