# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Compare with Previous on the revision form shows field and document changes."""
import json
import pathlib
import shutil
import subprocess
import unittest

SCRIPT = (pathlib.Path(__file__).resolve().parents[1]
          / "chatnext_plm/chatnext_plm/doctype/plm_item_revision/plm_item_revision.js")

HARNESS = r"""
const [script, result] = process.argv.slice(1);
const seen = { messages: [] };
let handlers;
global.__ = (text) => text;
global.frappe = {
  ui: { form: { on: (doctype, h) => { handlers = h; } } },
  model: { can_create: () => false },
  user: { has_role: () => false },
  utils: { escape_html: (s) => String(s).replace(/</g, "&lt;") },
  msgprint: (m) => seen.messages.push(m),
  call: () => Promise.resolve({ message: JSON.parse(result) }),
};
const buttons = {};
const frm = {
  doc: { name: "P-B", part_number: "P", previous_revision: "P-A", state: "Draft" },
  is_new: () => false, add_custom_button: (label, fn) => { buttons[label] = fn; },
};
require(script);
handlers.refresh(frm);
buttons["Compare with Previous"]().then(() => console.log(JSON.stringify(seen)));
"""

NONE = {"added": [], "removed": [], "changed": []}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class TestCompareWithPrevious(unittest.TestCase):
    def compare(self, fields=(), documents=NONE):
        result = {"fields": list(fields), "documents": documents}
        out = subprocess.run(["node", "-e", HARNESS, str(SCRIPT), json.dumps(result)],
                             capture_output=True, text=True, check=True).stdout
        return json.loads(out)["messages"][0]["message"]

    def test_document_changes_are_listed_and_escaped(self):
        message = self.compare(documents={
            "added": ["<DOC-2>"], "removed": ["DOC-1"],
            "changed": [{"document": "DOC-3", "old": "Drawing", "new": None}]})
        for cell in ("<td>&lt;DOC-2></td><td></td><td>Added</td>", "<td>DOC-1</td><td>Removed</td><td></td>",
                     "<td>DOC-3</td><td>Drawing</td><td></td>"):
            self.assertIn(cell, message)
        self.assertNotIn("No changes", message)

    def test_field_changes_alone(self):
        message = self.compare(fields=[{"field": "title", "label": "Title", "old": "a", "new": "b"},
                                       {"field": "class_attributes", "label": "Coated", "old": 1, "new": 0}])
        self.assertIn("<td>Title</td><td>a</td><td>b</td>", message)
        self.assertIn("<td>Coated</td><td>1</td><td>0</td>", message)

    def test_identical_revisions(self):
        self.assertEqual(self.compare(), "No changes.")


if __name__ == "__main__":
    unittest.main()
