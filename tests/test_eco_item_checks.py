# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Rows that release would refuse are refused while the ECO can still be edited."""
import copy
import json
import pathlib
import shutil
import subprocess
import unittest

from tests.test_eco_release_controller import ECOControllerCase

SCRIPT = (pathlib.Path(__file__).resolve().parent.parent
          / "chatnext_plm" / "chatnext_plm" / "doctype" / "plm_eco" / "plm_eco.js")


class TestAffectedItemPairs(ECOControllerCase):
    def draft(self, a="P-A", b="P-B"):
        return self.eco(state="Draft", items=((a, b),), decision="Pending")

    def refused(self, doc, text):
        with self.assertRaisesRegex(self.frappe.ValidationError, text):
            doc.validate()

    def test_a_releasable_row_is_accepted(self):
        for source in ("Released", "Obsolete"):
            self.revisions(("P-A", source), ("P-B", "In Review"))
            self.draft().validate()

    def test_rows_release_would_refuse(self):
        self.revisions(("P-A", "Released"), ("P-B", "Released"), ("P-C", "Draft"),
                       ("P-D", "Draft"), ("Q-A", "Released"))
        self.refused(self.draft("Q-A", "P-C"), "different parts")
        self.refused(self.draft("P-A", "P-B"), "P-B is Released")
        self.refused(self.draft("P-D", "P-C"), "P-D is Draft")

    def test_a_stale_row_does_not_stop_cancelling(self):
        self.revisions(("P-A", "Released"), ("P-B", "Cancelled"))
        doc = self.draft()
        doc._before = copy.deepcopy(doc)
        doc.state = "Cancelled"
        doc.validate()


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class TestAffectedItemPickers(unittest.TestCase):
    def test_pickers_offer_only_states_release_accepts(self):
        harness = r"""
        const seen = {};
        let handlers;
        global.__ = (t) => t;
        global.frappe = { ui: { form: { on: (d, h) => { handlers = h; } } } };
        require(process.argv[1]);
        handlers.setup({ set_query: (field, table, query) => { seen[`${table}.${field}`] = query().filters; } });
        console.log(JSON.stringify(seen));
        """
        out = subprocess.run(["node", "-e", harness, str(SCRIPT)],
                             capture_output=True, text=True, check=True).stdout
        self.assertEqual(json.loads(out), {
            "affected_items.item_revision_from": {"state": ["in", ["Released", "Obsolete"]]},
            "affected_items.item_revision_to": {"state": ["in", ["Draft", "In Review"]]}})


if __name__ == "__main__":
    unittest.main()
