# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Forms offer only the actions the server would accept from this user."""
import json
import pathlib
import shutil
import subprocess
import unittest

DOCTYPES = pathlib.Path(__file__).resolve().parents[1] / "chatnext_plm/chatnext_plm/doctype"

HARNESS = r"""
const [script, scenario] = process.argv.slice(1);
const { doc, write = false, create = false, roles = [], press, fields } = JSON.parse(scenario);
const buttons = [];
const actions = {};
const opened = [];
let handlers;
global.__ = (text) => text;
global.frappe = {
  ui: { form: { on: (doctype, h) => { handlers = h; } } },
  model: {
    can_write: () => write,
    can_create: () => create,
    with_doctype: (doctype, done) => done(),
    get_new_doc: (doctype) => { const d = { doctype, affected_items: [] }; opened.push(d); return d; },
    add_child: (parent, field) => { const row = {}; parent[field].push(row); return row; },
  },
  set_route: () => {},
  user: { has_role: (wanted) => [].concat(wanted).some((r) => roles.includes(r)) },
  session: { user: "me@example.com" },
  utils: { escape_html: (s) => s },
};
require(script);
if (scenario.includes('"action"')) {
  const sent = [];
  global.frappe.dom = { unfreeze() {} };
  global.frappe.prompt = (fields, done) => done({ reason: "Why" });
  global.frappe.call = (request) => { sent.push([request.method, request.args]); return { then() {} }; };
  const waits = handlers.before_workflow_action({ doc, selected_workflow_action: JSON.parse(scenario).action });
  console.log(JSON.stringify([Boolean(waits), sent]));
  process.exit(0);
}
handlers.refresh({ doc, is_new: () => false,
                   add_custom_button: (label, action) => { buttons.push(label); actions[label] = action; },
                   dashboard: { set_headline() {} } });
if (press) actions[press]();
const seen = (d) => fields ? fields.map((f) => d[f]) : [d.doctype, d.affected_items];
console.log(JSON.stringify(press ? opened.map(seen) : buttons));
"""


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class TestFormButtons(unittest.TestCase):
    def buttons(self, name, **scenario):
        script = DOCTYPES / name / (name + ".js")
        out = subprocess.run(["node", "-e", HARNESS, str(script), json.dumps(scenario)],
                             capture_output=True, text=True, check=True).stdout
        return json.loads(out)

    def press(self, label, name, **scenario):
        """The new records that pressing the button prepares."""
        return self.buttons(name, press=label, **scenario)

    def test_a_reader_is_not_offered_a_new_revision(self):
        doc = {"state": "Released", "part_number": "PN-1"}
        self.assertEqual(self.buttons("plm_item_revision", doc=doc), ["Revision History"])
        self.assertIn("New Revision", self.buttons("plm_item_revision", doc=doc, create=True))

    def test_the_change_order_of_a_request_stays_linked_to_it(self):
        # frappe.new_doc leaves out no_copy fields from its options, so the form sets them itself.
        doc = {"name": "ECR-1", "state": "Approved", "title": "Thicker", "problem_statement": "Bends"}
        prefill = self.press("Create Change Order", "plm_ecr", doc=doc, create=True,
                             fields=["doctype", "source_ecr", "title", "reason"])
        self.assertEqual(prefill, [["PLM ECO", "ECR-1", "Thicker", "Bends"]])

    def test_rejecting_a_request_asks_for_the_reason(self):
        doc = {"name": "ECR-1", "state": "Submitted"}
        waits, sent = self.buttons("plm_ecr", doc=doc, action="Reject")
        self.assertTrue(waits, "the plain workflow action must not run")
        self.assertEqual(sent, [["chatnext_plm.chatnext_plm.doctype.plm_ecr.plm_ecr.reject",
                                 {"name": "ECR-1", "reason": "Why"}]])
        self.assertEqual(self.buttons("plm_ecr", doc=doc, action="Approve"), [False, []])

    def test_a_change_order_starts_from_a_draft_revision(self):
        doc = {"state": "Draft", "part_number": "PN-1", "previous_revision": "PN-1-A"}
        self.assertNotIn("Raise Change Order", self.buttons("plm_item_revision", doc=doc))
        self.assertIn("Raise Change Order",
                      self.buttons("plm_item_revision", doc=doc, create=True))
        for state in ("In Review", "Released", "Obsolete", "Cancelled"):
            self.assertNotIn("Raise Change Order", self.buttons(
                "plm_item_revision", doc=dict(doc, state=state), create=True), state)

    def test_the_new_change_order_carries_both_revisions(self):
        doc = {"name": "PN-1-B", "state": "Draft", "part_number": "PN-1",
               "previous_revision": "PN-1-A"}
        prefill = self.press("Raise Change Order", "plm_item_revision", doc=doc, create=True)
        self.assertEqual(prefill, [["PLM ECO", [
            {"item_revision_from": "PN-1-A", "item_revision_to": "PN-1-B"}]]])

    def test_a_reader_is_offered_no_document_actions(self):
        for doc in ({"state": "Draft"}, {"state": "Draft", "checked_out_by": "you@example.com"},
                    {"state": "Released"}):
            self.assertEqual(self.buttons("plm_document", doc=doc), [], doc)

    def test_someone_elses_check_out_offers_only_what_the_server_accepts(self):
        doc = {"state": "Draft", "checked_out_by": "you@example.com"}
        for role, expected in (("PLM Engineer", []),
                               ("PLM Document Controller", ["Cancel Check Out"]),
                               ("PLM Manager", ["Check In", "Cancel Check Out"])):
            self.assertEqual(self.buttons("plm_document", doc=doc, write=True, roles=[role]),
                             expected, role)
        mine = dict(doc, checked_out_by="me@example.com")
        self.assertEqual(self.buttons("plm_document", doc=mine, write=True, roles=["PLM Engineer"]),
                         ["Check In", "Cancel Check Out"])

    def test_only_release_roles_are_offered_release_and_obsolete(self):
        for state, label in (("Draft", "Release"), ("Released", "Make Obsolete")):
            doc = {"state": state}
            engineer = self.buttons("plm_document", doc=doc, write=True, roles=["PLM Engineer"])
            self.assertNotIn(label, engineer)
            for role in ("PLM Document Controller", "PLM Manager"):
                self.assertIn(label, self.buttons("plm_document", doc=doc, write=True, roles=[role]))

    def test_revise_is_offered_on_a_released_document_to_who_may_create(self):
        doc = {"state": "Released"}
        engineer = {"write": True, "roles": ["PLM Engineer"]}
        self.assertNotIn("Revise", self.buttons("plm_document", doc=doc, **engineer))
        self.assertIn("Revise", self.buttons("plm_document", doc=doc, create=True, **engineer))
        for state in ("Draft", "Obsolete"):
            self.assertNotIn("Revise", self.buttons(
                "plm_document", doc={"state": state}, create=True, **engineer), state)


if __name__ == "__main__":
    unittest.main()
