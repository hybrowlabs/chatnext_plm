# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The Sample Data buttons of PLM Settings ask first, and say what a yes does (#792)."""
import json
import shutil
import subprocess
import unittest

from tests.test_adopt_button import SCRIPT

HARNESS = r"""
const [script, scenario] = process.argv.slice(1);
const { button, yes, answers } = JSON.parse(scenario);
const out = { calls: [], asked: [], messages: [] };
let handlers;
const buttons = {};
const ask = (kind, title, text, run, action, dismiss) => {
  out.asked.push({ kind, title, text, action, dismiss });
  if (yes) run();
};
global.__ = (text, args = []) => args.reduce((t, a, i) => t.replace(`{${i}}`, a), text);
global.frappe = {
  ui: { form: { on: (doctype, h) => { handlers = h; } } },
  user: { has_role: (wanted) => wanted.includes("System Manager") },
  utils: { escape_html: (s) => s.replace(/</g, "&lt;") },
  warn: (title, text, run, action, minimizable, dismiss) => ask("danger", title, text, run, action, dismiss),
  confirm: (text, run, no, action, dismiss) => ask("question", null, text, run, action, dismiss),
  msgprint: ({ title, message }) => out.messages.push([title, message]),
  call: ({ method, type, callback }) => {
    const name = method.split(".").pop();
    out.calls.push([type, name]);
    callback({ message: answers[name] });
  },
};
require(script);
handlers.refresh({ add_custom_button: (label, fn, menu) => { if (menu) buttons[label] = fn; } });
buttons[button]();
console.log(JSON.stringify(out));
"""
PLAN = {"removed": {"PLM Item Revision": 3, "PLM ECO": 1, "Item": 2, "Item Price": 1}, "kept": []}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class TestSampleButtons(unittest.TestCase):
    def press(self, button, yes, **answers):
        scenario = json.dumps({"button": button, "yes": yes, "answers": answers})
        return json.loads(subprocess.run(["node", "-e", HARNESS, str(SCRIPT), scenario],
                                         capture_output=True, text=True, check=True).stdout)

    def test_the_removal_is_asked_as_a_danger_and_names_its_action(self):
        seen = self.press("Remove", False, preview_removal=PLAN)
        asked, = seen["asked"]
        # frappe.warn draws the action in red, with Cancel beside it.
        self.assertEqual((asked["kind"], asked["title"], asked["action"]),
                         ("danger", "Remove sample data?", "Delete sample data"))
        self.assertEqual(seen["calls"], [["GET", "preview_removal"]])

    def test_the_records_have_the_names_that_people_use(self):
        asked, = self.press("Remove", False, preview_removal=PLAN)["asked"]
        for line in ("Part revisions: 3", "Changes: 1", "ERPNext Items: 2", "Item Price: 1"):
            self.assertIn("<li>%s</li>" % line, asked["text"])
        self.assertNotIn("PLM ", asked["text"])

    def test_a_yes_removes_and_reports(self):
        kept = [{"doctype": "PLM BOM", "name": "<b>B", "reason": "your BOM uses it"}]
        seen = self.press("Remove", True, preview_removal=PLAN,
                          remove_sample_data={"removed": {"PLM BOM": 1}, "kept": kept})
        self.assertEqual(seen["calls"][1:], [["POST", "remove_sample_data"]])
        (title, message), = seen["messages"]
        self.assertEqual(title, "Sample data removed")
        self.assertIn("BOMs: 1", message)
        self.assertIn("PLM BOM &lt;b>B: your BOM uses it", message)

    def test_nothing_to_remove_asks_nothing(self):
        seen = self.press("Remove", True, preview_removal={"removed": {}, "kept": []})
        self.assertEqual((seen["asked"], seen["messages"][0][0]), ([], "Nothing to remove"))

    def test_loading_names_its_action_too(self):
        status = {"sample_records": 0, "own_parts": 4}
        seen = self.press("Load", False, get_sample_status=status)
        asked, = seen["asked"]
        self.assertEqual((asked["action"], asked["dismiss"]), ("Load sample data", "Cancel"))
        self.assertIn("4 parts of your own", asked["text"])
        self.assertEqual(seen["calls"], [["GET", "get_sample_status"]])
        seen = self.press("Load", True, get_sample_status=status, load_sample_data={"PLM BOM": 2})
        self.assertEqual((seen["calls"][1], seen["messages"]),
                         (["POST", "load_sample_data"], [["Sample data loaded", "<ul><li>BOMs: 2</li></ul>"]]))


if __name__ == "__main__":
    unittest.main()
