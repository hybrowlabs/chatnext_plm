# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Obsolete, on the part form and the part page, asks first and names the assemblies (#925)."""
import json
import pathlib
import shutil
import subprocess
import unittest

from chatnext_plm.logic import studio_pages

SCRIPT = (pathlib.Path(__file__).resolve().parents[1]
          / "chatnext_plm/chatnext_plm/doctype/plm_item_revision/plm_item_revision.js")

# Fires before_workflow_action the way the desk does: frozen, waiting on the returned promise.
HARNESS = r"""
const [script, scenario] = process.argv.slice(1);
const { action, users, answer } = JSON.parse(scenario);
const seen = { calls: [], asked: [], frozen: 1, workflow: "waiting" };
let handlers;
global.__ = (text, args = []) => args.reduce((t, v, i) => t.replace(`{${i}}`, v), text);
global.frappe = {
  ui: { form: { on: (doctype, h) => { handlers = h; } } },
  dom: { unfreeze: () => { seen.frozen = 0; }, freeze: () => { seen.frozen = 1; } },
  utils: { escape_html: (s) => s.replace(/</g, "&lt;") },
  confirm: (message, yes) => { seen.asked.push(message); seen.frozenAtDialog = seen.frozen; if (answer) yes(); },
  call: ({ method, args }) => { seen.calls.push([method, args]);
                                return Promise.resolve({ message: { where_used: users } }); },
};
require(script);
const frm = { doc: { name: "P-A" }, selected_workflow_action: action };
Promise.resolve(handlers.before_workflow_action(frm)).then(() => { seen.workflow = "continues"; });
setImmediate(() => console.log(JSON.stringify(seen)));
"""


def users(*rows):
    return [{"parent": name, "state": state, "level": level} for name, state, level in rows]


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class TestObsoleteAction(unittest.TestCase):
    def fire(self, action="Obsolete", used_by=(), answer=True):
        scenario = json.dumps({"action": action, "users": used_by, "answer": answer})
        return json.loads(subprocess.run(["node", "-e", HARNESS, str(SCRIPT), scenario],
                                         capture_output=True, text=True, check=True).stdout)

    def test_it_names_the_released_assemblies_that_use_the_part_directly(self):
        seen = self.fire(used_by=users(("A<b>", "Released", 1), ("DRAFT", "Draft", 1), ("OLD", "Obsolete", 1),
                                       ("TOP", "Released", 2)))
        self.assertEqual(seen["calls"], [["chatnext_plm.api.engineer.get_part", {"name": "P-A"}]])
        message, = seen["asked"]
        self.assertIn("cannot be undone", message)
        self.assertIn("still use it: A&lt;b>. Release", message)
        self.assertEqual(seen["frozenAtDialog"], 0)
        self.assertEqual((seen["workflow"], seen["frozen"]), ("continues", 1))

    def test_a_long_list_is_cut(self):
        message, = self.fire(used_by=users(*(("A%d" % n, "Released", 1) for n in range(7))))["asked"]
        self.assertIn("A3, A4 and 2 more. Release", message)

    def test_a_part_nobody_uses_or_without_bom_access_is_still_asked_about(self):
        for used_by in ([], None):
            message, = self.fire(used_by=used_by)["asked"]
            self.assertTrue(message.endswith("This cannot be undone."), message)

    def test_without_a_yes_the_action_does_not_run(self):
        seen = self.fire(answer=False)
        self.assertEqual((seen["workflow"], seen["frozen"]), ("waiting", 0))

    def test_other_actions_are_left_to_the_workflow(self):
        seen = self.fire("Submit for Review")
        self.assertEqual((seen["calls"], seen["asked"], seen["workflow"]), ([], [], "continues"))


# The button's script as Studio runs it; it is asked for the dialog, not for an answer.
PAGE_HARNESS = r"""
const [script, scenario] = process.argv.slice(1);
const { action, users } = JSON.parse(scenario);
const seen = { calls: [], asked: [] };
const call = (method, args) => { seen.calls.push(args); return new Promise(() => {}); };
const dialog = { confirm: (options) => seen.asked.push(options.message) };
new Function("dataItem", "part", "route", "call", "dialog", "toast", script)(
  { action }, { data: { where_used: users } }, { params: { name: "P-A" } }, call, dialog, {});
console.log(JSON.stringify(seen));
"""


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class TestObsoleteOnThePartPage(unittest.TestCase):
    def click(self, action="Obsolete", used_by=()):
        scenario = json.dumps({"action": action, "users": used_by})
        return json.loads(subprocess.run(["node", "-e", PAGE_HARNESS, studio_pages.PART_ACTION, scenario],
                                         capture_output=True, text=True, check=True).stdout)

    def test_it_names_the_same_assemblies_as_the_desk_form(self):
        seen = self.click(used_by=users(("ASM-A", "Released", 1), ("DRAFT", "Draft", 1), ("TOP", "Released", 2)))
        self.assertEqual(seen, {"calls": [], "asked": [
            "This cannot be undone. These released assemblies still use it: ASM-A. "
            "Release new BOMs without it for them."]})

    def test_a_long_list_is_cut(self):
        message, = self.click(used_by=users(*(("A%d" % n, "Released", 1) for n in range(7))))["asked"]
        self.assertIn("A3, A4 and 2 more. Release", message)

    def test_a_part_nobody_uses_or_without_bom_access_is_still_asked_about(self):
        for used_by in ([], None):
            self.assertEqual(self.click(used_by=used_by)["asked"], ["This cannot be undone."])

    def test_only_obsolete_names_them(self):
        used_by = users(("ASM-A", "Released", 1))
        self.assertEqual(self.click("Cancel", used_by)["asked"], ["This cannot be undone."])
        self.assertEqual(self.click("Submit for Review", used_by),
                         {"calls": [{"name": "P-A", "action": "Submit for Review"}], "asked": []})


if __name__ == "__main__":
    unittest.main()
