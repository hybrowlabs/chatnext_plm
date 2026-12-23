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
const { doc, write = false, create = false, roles = [] } = JSON.parse(scenario);
const buttons = [];
let handlers;
global.__ = (text) => text;
global.frappe = {
  ui: { form: { on: (doctype, h) => { handlers = h; } } },
  model: { can_write: () => write, can_create: () => create },
  user: { has_role: (wanted) => [].concat(wanted).some((r) => roles.includes(r)) },
  session: { user: "me@example.com" },
  utils: { escape_html: (s) => s },
};
require(script);
handlers.refresh({ doc, is_new: () => false, add_custom_button: (label) => buttons.push(label),
                   dashboard: { set_headline() {} } });
console.log(JSON.stringify(buttons));
"""


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class TestFormButtons(unittest.TestCase):
    def buttons(self, name, **scenario):
        script = DOCTYPES / name / (name + ".js")
        out = subprocess.run(["node", "-e", HARNESS, str(script), json.dumps(scenario)],
                             capture_output=True, text=True, check=True).stdout
        return json.loads(out)

    def test_a_reader_is_not_offered_a_new_revision(self):
        doc = {"state": "Released", "part_number": "PN-1"}
        self.assertEqual(self.buttons("plm_item_revision", doc=doc), ["Revision History"])
        self.assertIn("New Revision", self.buttons("plm_item_revision", doc=doc, create=True))

    def test_a_reader_is_offered_no_document_actions(self):
        for doc in ({"state": "Draft"}, {"state": "Draft", "checked_out_by": "you@example.com"},
                    {"state": "Released"}):
            self.assertEqual(self.buttons("plm_document", doc=doc), [], doc)

    def test_only_release_roles_are_offered_release_and_obsolete(self):
        for state, label in (("Draft", "Release"), ("Released", "Make Obsolete")):
            doc = {"state": state}
            engineer = self.buttons("plm_document", doc=doc, write=True, roles=["PLM Engineer"])
            self.assertNotIn(label, engineer)
            for role in ("PLM Document Controller", "PLM Manager"):
                self.assertIn(label, self.buttons("plm_document", doc=doc, write=True, roles=[role]))


if __name__ == "__main__":
    unittest.main()
