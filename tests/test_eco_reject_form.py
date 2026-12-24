# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The workflow Reject action on the ECO form asks for a reason and records it."""
import json
import pathlib
import shutil
import subprocess
import unittest

SCRIPT = (pathlib.Path(__file__).resolve().parent.parent
          / "chatnext_plm" / "chatnext_plm" / "doctype" / "plm_eco" / "plm_eco.js")

# Fires before_workflow_action the way the desk does: frozen, waiting on the returned promise.
HARNESS = r"""
const [script, action] = process.argv.slice(1);
const seen = { calls: [], fields: [], reloads: 0, frozen: 1, workflow: "waiting" };
let handlers;
global.__ = (text) => text;
global.frappe = {
  ui: { form: { on: (doctype, h) => { handlers = h; } } },
  dom: { unfreeze: () => { seen.frozen = 0; } },
  prompt: (fields, done) => { seen.fields = fields.map((f) => [f.fieldname, f.reqd]);
                              seen.frozenAtPrompt = seen.frozen;
                              done({ reason: "Wrong material" }); },
  call: (opts) => { seen.calls.push([opts.method, opts.args]); return Promise.resolve({}); },
};
const frm = { doc: { name: "ECO-1" }, selected_workflow_action: action,
              reload_doc: () => { seen.reloads += 1; } };
require(script);
Promise.resolve(handlers.before_workflow_action(frm)).then(
  () => { seen.workflow = "continues"; },
  () => { seen.workflow = "stopped"; },
);
// The desk does not catch a rejection, so a stopped action must simply stay pending.
setImmediate(() => console.log(JSON.stringify(seen)));
"""


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class TestEcoRejectForm(unittest.TestCase):
    def fire(self, action):
        out = subprocess.run(["node", "-e", HARNESS, str(SCRIPT), action],
                             capture_output=True, text=True, check=True).stdout
        return json.loads(out)

    def test_reject_records_the_reason_and_replaces_the_plain_action(self):
        seen = self.fire("Reject")
        self.assertEqual(seen["fields"], [["reason", 1]])
        self.assertEqual(seen["frozenAtPrompt"], 0)
        self.assertEqual(seen["calls"], [[
            "chatnext_plm.chatnext_plm.doctype.plm_eco.plm_eco.decide",
            {"name": "ECO-1", "decision": "Rejected", "comment": "Wrong material"}]])
        self.assertEqual((seen["reloads"], seen["workflow"]), (1, "waiting"))

    def test_other_actions_are_left_to_the_workflow(self):
        seen = self.fire("Approve")
        self.assertEqual((seen["calls"], seen["workflow"]), ([], "continues"))


if __name__ == "__main__":
    unittest.main()
