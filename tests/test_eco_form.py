# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The ECO form offers Refresh Impact; release needs the summary it stores."""
import json
import pathlib
import shutil
import subprocess
import unittest

SCRIPT = (pathlib.Path(__file__).resolve().parent.parent
          / "chatnext_plm" / "chatnext_plm" / "doctype" / "plm_eco" / "plm_eco.js")

# Loads the form script with a stubbed desk, runs refresh and clicks what it added.
HARNESS = r"""
const [script, scenario] = process.argv.slice(1);
const { state, isNew = false, write = 1, locked = false, dirty = false,
        roles = [], approvals = [], tasks = [] } = JSON.parse(scenario);
const seen = { buttons: [], calls: [], messages: [], reloads: 0 };
let handlers;
global.__ = (text) => text;
global.frappe = {
  session: { user: "me@example.com" },
  model: { can_write: () => !!write },
  ui: { form: { on: (doctype, h) => { seen.doctype = doctype; handlers = h; } } },
  utils: { escape_html: (s) => s.replace(/</g, "&lt;") },
  msgprint: (m) => seen.messages.push(m),
  user: { has_role: (wanted) => wanted.some((r) => roles.includes(r)) },
  prompt: (fields, done) => { seen.fields = fields;
                              const value = fields[0].options[0].value;
                              return done({ approval_row: value, task: value, user: "b@example.com" }); },
  call: (opts) => { seen.calls.push([opts.method, opts.args]);
                    return Promise.resolve({ message: { summary: "Open work orders: <1>" } }); },
};
const clicks = [];
const frm = {
  doc: { name: "ECO-1", state, approvals, tasks }, perm: [{ write: locked ? 0 : write }],
  is_new: () => isNew, is_dirty: () => dirty,
  reload_doc: () => { seen.reloads += 1; },
  add_custom_button: (label, fn) => { seen.buttons.push(label); clicks.push(fn); },
};
require(script);
handlers.refresh(frm);
Promise.all(clicks.map((fn) => fn())).then(() => console.log(JSON.stringify(seen)));
"""


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class TestEcoForm(unittest.TestCase):
    def run_form(self, **scenario):
        out = subprocess.run(["node", "-e", HARNESS, str(SCRIPT), json.dumps(scenario)],
                             capture_output=True, text=True, check=True).stdout
        return json.loads(out)

    def test_refresh_impact_computes_shows_and_reloads(self):
        for state in ("Draft", "In Approval", "Approved"):
            seen = self.run_form(state=state)
            self.assertEqual((seen["doctype"], seen["buttons"]), ("PLM ECO", ["Refresh Impact"]), state)
            self.assertEqual(seen["calls"], [["chatnext_plm.chatnext_plm.impact.refresh_impact",
                                              {"name": "ECO-1"}]])
            self.assertIn("Open work orders: &lt;1>", seen["messages"][0]["message"])
            self.assertEqual(seen["reloads"], 1)

    def test_no_button_where_the_server_would_refuse(self):
        for scenario in ({"state": "Released"}, {"state": "Cancelled"},
                         {"state": "Draft", "isNew": True}, {"state": "Draft", "write": 0}):
            self.assertEqual(self.run_form(**scenario)["buttons"], [], scenario)

    def test_workflow_lock_does_not_hide_the_button(self):
        # The workflow locks a Draft to engineers; managers may still refresh its impact.
        self.assertEqual(self.run_form(state="Draft", locked=True)["buttons"], ["Refresh Impact"])

    def test_unsaved_changes_are_not_thrown_away(self):
        seen = self.run_form(state="Draft", dirty=True)
        self.assertEqual((seen["calls"], seen["reloads"]), ([], 0))
        self.assertIn("Save", seen["messages"][0])

    APPROVALS = [{"name": "r1", "approver_role": "PLM Approver", "decision": "Approved"},
                 {"name": "r2", "approver_role": "PLM Quality Manager", "decision": "Pending"}]

    def test_manager_reassigns_a_pending_approval(self):
        seen = self.run_form(state="In Approval", write=0, roles=["PLM Manager"], approvals=self.APPROVALS)
        self.assertEqual(seen["buttons"], ["Reassign Approver"])
        self.assertEqual([o["value"] for o in seen["fields"][0]["options"]], ["r2"])
        self.assertEqual(seen["calls"], [["chatnext_plm.api.manager.reassign_approver",
                                          {"eco": "ECO-1", "approval_row": "r2", "user": "b@example.com"}]])
        self.assertEqual(seen["reloads"], 1)

    def test_reassigning_keeps_unsaved_changes(self):
        seen = self.run_form(state="In Approval", roles=["PLM Manager"], approvals=self.APPROVALS,
                             dirty=True, write=0)
        self.assertEqual((seen["calls"], seen["reloads"]), ([], 0))
        self.assertIn("Save", seen["messages"][0])

    def test_no_reassign_without_the_role_or_a_pending_approval(self):
        done = [self.APPROVALS[0]]
        for scenario in ({"state": "In Approval", "roles": ["PLM Approver"], "approvals": self.APPROVALS},
                         {"state": "In Approval", "roles": ["PLM Manager"], "approvals": done},
                         {"state": "Approved", "roles": ["PLM Manager"], "approvals": self.APPROVALS}):
            self.assertNotIn("Reassign Approver", self.run_form(**scenario)["buttons"], scenario)

    TASKS = [{"name": "t1", "subject": "Draw", "assigned_to": "me@example.com", "status": "Done"},
             {"name": "t2", "subject": "Test", "assigned_to": "me@example.com", "status": "Open"},
             {"name": "t3", "subject": "Quote", "assigned_to": "b@example.com", "status": "Open"}]

    def test_the_holder_finishes_their_task_in_any_state_without_write_access(self):
        for state in ("Draft", "In Approval", "Released"):
            seen = self.run_form(state=state, write=0, locked=True, tasks=self.TASKS)
            self.assertEqual(seen["buttons"], ["Finish Task"])
            self.assertEqual([o["value"] for o in seen["fields"][0]["options"]], ["t2"])
            self.assertEqual(seen["calls"], [["chatnext_plm.chatnext_plm.doctype.plm_eco.plm_eco.finish_task",
                                              {"name": "ECO-1", "task": "t2"}]])
            self.assertEqual(seen["reloads"], 1)

    def test_a_manager_finishes_the_task_of_another_person(self):
        seen = self.run_form(state="Released", write=0, roles=["PLM Manager"], tasks=self.TASKS)
        self.assertEqual([o["value"] for o in seen["fields"][0]["options"]], ["t2", "t3"])

    def test_no_finish_without_an_open_task_or_with_unsaved_changes(self):
        for scenario in ({"tasks": self.TASKS[:1]}, {"tasks": self.TASKS[2:]}, {"tasks": self.TASKS, "isNew": True}):
            self.assertEqual(self.run_form(state="Released", write=0, **scenario)["buttons"], [], scenario)
        seen = self.run_form(state="Released", write=0, dirty=True, tasks=self.TASKS)
        self.assertEqual((seen["calls"], seen["reloads"]), ([], 0))
        self.assertIn("Save", seen["messages"][0])


if __name__ == "__main__":
    unittest.main()
