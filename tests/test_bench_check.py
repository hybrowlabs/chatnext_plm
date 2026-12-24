# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""The bench check (#324): what can be verified without a bench."""
import pathlib
import py_compile
import subprocess
import unittest

from chatnext_plm.logic import cad
from tests.fake_frappe import FrappeTest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "bench_check.sh"
BROWSER = ROOT / "scripts" / "viewer_check.py"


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
                     self.check.cad_preview, self.check.large_cad):
            with self.assertRaisesRegex(AssertionError, "allow_tests"):
                step()

    def test_the_large_model_is_near_the_cap_and_still_previewable(self):
        data = self.check.large_stl()
        self.assertEqual(len(data), self.check.LARGE_BYTES)
        self.assertGreaterEqual(len(data), 50 * 1000 * 1000)
        self.assertLessEqual(len(data), cad.size_limit(50))
        self.assertEqual(cad.parse("large.stl", data)["summary"]["triangle_count"], 1000000)

    def test_a_download_without_a_log_row_fails(self):
        self.frappe.conf = {"allow_tests": 1}
        self.frappe.db.get_value = lambda doctype, filters, field: "DOC-1"
        self.frappe.db.exists = lambda doctype, filters: False
        with self.assertRaisesRegex(AssertionError, "No download log"):
            self.check.downloads_logged()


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
                 "bench_check.cad_preview", "bench_check.large_cad", "serve --port",
                 "scripts/viewer_check.py", "bench_check.downloads_logged",
                 "uninstall-app chatnext_plm"]
        at = 0
        for step in steps:
            at = self.text.index(step, at) + len(step)
        self.assertIn("trap cleanup EXIT", self.text)
        self.assertIn("drop-site", self.text)

    def test_a_skipped_browser_check_is_named_in_the_result(self):
        self.assertIn('-c "import playwright"', self.text)
        self.assertIn("browser check skipped", self.text)

    def test_the_browser_check_compiles_and_looks_for_the_3d_renderer(self):
        py_compile.compile(str(BROWSER), doraise=True)
        text = BROWSER.read_text()
        # The fallback viewer also draws a canvas; only three.js marks its own.
        self.assertIn("canvas[data-engine]", text)
        for title in ("Gate model", "Gate large model"):
            self.assertIn(title, text)


if __name__ == "__main__":
    unittest.main()
