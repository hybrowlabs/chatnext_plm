# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""The bench check (#324): what can be verified without a bench."""
import pathlib
import subprocess
import unittest

from tests.fake_frappe import FrappeTest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "bench_check.sh"


class TestShippedRecords(FrappeTest):
    def setUp(self):
        super().setUp()
        self.check = self.load("bench_check")

    def test_covers_doctypes_fixtures_and_studio_pages(self):
        wanted = set(self.check.shipped_records())
        for record in (("DocType", "PLM BOM"), ("Role", "PLM Engineer"), ("Studio App", "plm"),
                       ("Workflow", "PLM ECO Workflow"), ("Studio Page", "plm-engineer-home"),
                       ("Custom Field", "BOM-plm_bom")):
            self.assertIn(record, wanted)

    def test_names_what_the_site_is_missing(self):
        self.frappe.db.exists = lambda doctype, name: name != "PLM BOM"
        with self.assertRaisesRegex(AssertionError, "DocType PLM BOM"):
            self.check.records()

    def test_refuses_to_write_to_a_site_that_does_not_allow_tests(self):
        self.frappe.conf = {}
        for step in (self.check.setup_site, self.check.release, self.check.synced,
                     self.check.cad_preview):
            with self.assertRaisesRegex(AssertionError, "allow_tests"):
                step()


class TestScript(unittest.TestCase):
    def setUp(self):
        self.text = SCRIPT.read_text()

    def test_is_valid_shell(self):
        subprocess.run(["sh", "-n", str(SCRIPT)], check=True)

    def test_runs_every_step_in_order_and_always_drops_its_site(self):
        steps = ["new-site", "install-app erpnext", "install-app chatnext_plm",
                 "bench_check.setup_site", "migrate", "migrate", "build --app chatnext_plm",
                 "generate_demo_data", "bench_check.records", "bench_check.release",
                 "bench worker", "bench_check.synced",
                 "bench_check.cad_preview", "uninstall-app chatnext_plm"]
        at = 0
        for step in steps:
            at = self.text.index(step, at) + len(step)
        self.assertIn("trap cleanup EXIT", self.text)
        self.assertIn("drop-site", self.text)


if __name__ == "__main__":
    unittest.main()
