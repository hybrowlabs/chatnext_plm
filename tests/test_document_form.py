# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The document form's actions reload the record, so they wait until its edits are saved."""
import json
import pathlib
import shutil
import subprocess
import unittest

SCRIPT = (pathlib.Path(__file__).resolve().parents[1]
          / "chatnext_plm/chatnext_plm/doctype/plm_document/plm_document.js")

HARNESS = r"""
const [script, scenario] = process.argv.slice(1);
const { doc, dirty, parts = [] } = JSON.parse(scenario);
const seen = {};
let handlers;
let now, asked, query;
global.__ = (text, args = []) => args.reduce((t, v, i) => t.replace(`{${i}}`, v), text);
global.frappe = {
  ui: { form: { on: (doctype, h) => { handlers = h; } } },
  session: { user: "me@example.com" },
  user: { has_role: () => true },
  model: { can_write: () => true, can_create: () => true },
  confirm: (text, yes) => { now.push("confirm"); asked = text; return yes(); },
  utils: { escape_html: (s) => s.replace(/</g, "&lt;") },
  db: { get_list: (doctype, args) => { query = [doctype, args.filters, args.limit]; return Promise.resolve(parts); } },
  prompt: (fields, done) => { now.push("prompt"); return done({ file_url: "/private/files/a.pdf" }); },
  msgprint: (text) => now.push(text),
  set_route: () => now.push("route"),
};
const frm = {
  doc: { name: "DOC-1", ...doc }, is_new: () => false, is_dirty: () => dirty,
  dashboard: { set_headline: () => {} },
  reload_doc: () => now.push("reload"),
  call: (method) => { now.push(method); return Promise.resolve({ message: "DOC-2" }); },
  add_custom_button: (label, fn) => { seen[label] = fn; },
};
require(script);
handlers.refresh(frm);
(async () => {
  const out = {};
  for (const [label, fn] of Object.entries(seen)) {
    now = out[label] = [];
    await fn();
    await new Promise(setImmediate);
  }
  console.log(JSON.stringify({ out, asked, query }));
})();
"""

FREE = {"state": "Draft"}
HELD = {"state": "Draft", "checked_out_by": "me@example.com"}
RELEASED = {"state": "Released"}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class TestDocumentForm(unittest.TestCase):
    def run_form(self, **scenario):
        out = subprocess.run(["node", "-e", HARNESS, str(SCRIPT), json.dumps(scenario)],
                             capture_output=True, text=True, check=True).stdout
        return json.loads(out)

    def press_all(self, doc, dirty):
        """What happened after each button, by label."""
        return self.run_form(doc=doc, dirty=dirty)["out"]

    def asked_about(self, *parts):
        seen = self.run_form(doc=RELEASED, dirty=False, parts=[{"name": n, "state": s} for n, s in parts])
        self.assertEqual(seen["query"], [
            "PLM Item Revision", [["PLM Document Link", "document", "=", "DOC-1"],
                                  ["PLM Item Revision", "state", "in", ["Draft", "In Review", "Released"]]], 0])
        return seen["asked"]

    def test_make_obsolete_names_the_parts_that_still_use_the_document(self):
        self.assertTrue(self.asked_about().endswith("cannot be undone from the form."))
        text = self.asked_about(("P<b>-A", "Draft"), ("P<b>-A", "Draft"))  # linked twice
        self.assertTrue(text.endswith("still use it: P&lt;b>-A (Draft)."), text)
        text = self.asked_about(*(("P%d" % n, "Released") for n in reversed(range(7))))
        self.assertIn("P3 (Released), P4 (Released) and 2 more. The files", text)
        self.assertIn("suppliers no longer see them", text)

    def test_actions_on_a_saved_document(self):
        self.assertEqual(self.press_all(FREE, False), {
            "Check Out": ["check_out", "reload"], "Release": ["confirm", "release", "reload"],
            "Make Obsolete": ["confirm", "make_obsolete", "reload"]})
        self.assertEqual(self.press_all(HELD, False), {
            "Check In": ["prompt", "check_in", "reload"], "Cancel Check Out": ["undo_check_out", "reload"]})
        self.assertEqual(self.press_all(RELEASED, False), {
            "Revise": ["revise", "route"], "Make Obsolete": ["confirm", "make_obsolete", "reload"]})

    def test_unsaved_edits_stop_every_action_before_it_asks_anything(self):
        for doc in (FREE, HELD, RELEASED):
            for label, happened in self.press_all(doc, True).items():
                with self.subTest(label):
                    self.assertEqual(happened, ["Save the document first."])


if __name__ == "__main__":
    unittest.main()
