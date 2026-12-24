# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""Upgrading removes private values already sitting in the change history."""

import json
import pathlib
import unittest

from tests.fake_frappe import FrappeTest

PATCH = "chatnext_plm.patches.scrub_private_history"
APP = pathlib.Path(__file__).resolve().parent.parent / "chatnext_plm"


class TestScrubPrivateHistory(FrappeTest):
    def data(self, *changed):
        return json.dumps({"changed": list(changed), "added": []}, separators=(",", ":"))

    def test_only_private_values_of_an_eco_are_removed(self):
        secret = ["impact_summary", "", "Stock: 40"]
        title = ["title", "a", "b"]
        other = self.data(secret)
        untouched = self.data(title)
        self.frappe.tables["Version"] = [
            {"name": "1", "ref_doctype": "PLM ECO", "data": self.data(title, secret)},
            {"name": "2", "ref_doctype": "PLM ECO", "data": untouched},
            {"name": "3", "ref_doctype": "PLM BOM", "data": other},
            {"name": "4", "ref_doctype": "PLM ECO", "data": None},
        ]
        self.load("patches.scrub_private_history").execute()
        rows = [r["data"] for r in self.frappe.tables["Version"]]
        self.assertEqual(json.loads(rows[0])["changed"], [title])
        self.assertEqual(rows[1:], [untouched, other, None])

    def test_the_patch_runs_on_upgrade(self):
        post = (APP / "patches.txt").read_text().split("[post_model_sync]")[1]
        self.assertIn(PATCH, post.split())


if __name__ == "__main__":
    unittest.main()
