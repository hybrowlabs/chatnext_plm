# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""The bench check (#324): what can be verified without a bench."""
import contextlib
import importlib.util
import io
import os
import pathlib
import py_compile
import struct
import subprocess
import sys
import types
import unittest
from unittest import mock

from chatnext_plm.logic import cad, persona
from tests.fake_frappe import FrappeTest, Row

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
                     self.check.cad_preview, self.check.large_cad, self.check.controller_link):
            with self.assertRaisesRegex(AssertionError, "allow_tests"):
                step()

    def link(self, allowed_states, may_write=False):
        """Run the document controller's step where linking works for parts in *allowed_states*."""
        links, users = [], []

        def link_document(document, revision):
            if revision not in allowed_states:
                raise self.frappe.ValidationError
            links.append({"parenttype": "PLM Item Revision", "document": document, "parent": revision})

        class Doc(Row):
            def insert(self):
                return Row(name=self.get("title", "user"))

        api = types.ModuleType("chatnext_plm.api.doccontrol")
        api.link_document = link_document
        self.frappe.conf = {"allow_tests": 1}
        self.frappe.get_doc = Doc
        self.frappe.set_user = users.append
        self.frappe.has_permission = lambda *args: may_write
        self.frappe.db.commit = lambda: None
        self.frappe.tables["PLM Document Link"] = links
        self.check._part = lambda title: Row(name="Draft")
        self.check._release_part = lambda part: Row(name="Released")
        with mock.patch.dict(sys.modules, {"chatnext_plm.api.doccontrol": api}):
            try:
                self.check.controller_link()
            finally:
                self.assertEqual(users, [self.check.CONTROLLER, "Administrator"])

    def test_the_document_controller_links_to_a_draft_part_only(self):
        self.link(["Draft"])
        with self.assertRaisesRegex(AssertionError, "linked to a Released part"):
            self.link(["Draft", "Released"])
        with self.assertRaises(self.frappe.ValidationError):
            self.link([])
        with self.assertRaisesRegex(AssertionError, "proves nothing"):
            self.link(["Draft"], may_write=True)

    def test_the_large_model_is_near_the_cap_and_still_previewable(self):
        data = self.check.large_stl()
        self.assertEqual(len(data), self.check.LARGE_BYTES)
        self.assertGreaterEqual(len(data), 50 * 1000 * 1000)
        self.assertLessEqual(len(data), cad.size_limit(50))
        self.assertEqual(cad.parse("large.stl", data)["summary"]["triangle_count"], 1000000)

    def test_the_screenshot_box_is_a_closed_glb_facing_outwards(self):
        data = self.check.box_glb()
        self.assertEqual(cad.parse("box.glb", data)["summary"]["triangle_count"], 12)
        text_size = struct.unpack_from("<I", data, 12)[0]
        binary = data[28 + text_size:]
        points = [struct.unpack_from("<3f", binary, 12 * i) for i in range(8)]
        indices = struct.unpack_from("<36H", binary, 96)
        volume = 0
        for i in range(0, 36, 3):
            a, b, c = (points[n] for n in indices[i:i + 3])
            volume += (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0])
                       + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6
        # Positive and equal to width x height x depth only if every face winds outwards.
        self.assertAlmostEqual(volume, 3.0)

    def test_a_download_without_a_log_row_fails(self):
        self.frappe.conf = {"allow_tests": 1}
        self.frappe.db.get_value = lambda doctype, filters, field: "DOC-1"
        self.frappe.db.exists = lambda doctype, filters: False
        with self.assertRaisesRegex(AssertionError, "No download log"):
            self.check.downloads_logged()

def viewer():
    spec = importlib.util.spec_from_file_location("viewer_check", BROWSER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakePage:
    """Answers every expected call with *status* as soon as the page is opened."""

    def __init__(self, urls, status):
        self.urls, self.status, self.handlers = urls, status, {}

    def on(self, event, handler):
        self.handlers[event] = handler

    def goto(self, url):
        for method in self.urls:
            response = type("Response", (), {"url": "http://x/api/method/" + method, "status": self.status})
            self.handlers["response"](response)

    def get_by_role(self, role, name):
        return type("Locator", (), {"wait_for": lambda self, timeout: None})()

    def wait_for_timeout(self, ms):
        pass

    def close(self):
        pass


class TestPersonaPages(unittest.TestCase):
    def setUp(self):
        self.check = viewer()

    def test_every_page_with_a_fixed_address_is_opened(self):
        pages = dict(self.check.fixed_pages())
        for who in persona.PERSONAS:
            self.assertIn("/plm/" + who.key, pages)
            self.assertIn("chatnext_plm.api.common.get_navigation", pages["/plm/" + who.key])
        self.assertFalse([route for route in pages if ":" in route])

    def test_a_page_passes_when_its_calls_answer(self):
        urls = ["chatnext_plm.api.viewer.search_parts"]
        self.check.check_page(FakePage(urls, 200), "http://x", "/plm/viewer", urls)

    def test_a_refused_call_fails_the_page(self):
        urls = ["chatnext_plm.api.viewer.search_parts"]
        with self.assertRaisesRegex(AssertionError, "/plm/viewer.*search_parts answered 403"):
            self.check.check_page(FakePage(urls, 403), "http://x", "/plm/viewer", urls)

    def test_a_call_that_is_never_made_fails_the_page(self):
        with self.assertRaisesRegex(AssertionError, "did not call chatnext_plm.api.viewer.search_parts"):
            self.check.check_page(FakePage([], 200), "http://x", "/plm/viewer",
                                  ["chatnext_plm.api.viewer.search_parts"], seconds=0)


class FakeContext:
    """As Playwright: the context behind ``browser.new_page()`` takes no second page."""

    def __init__(self, owned=False):
        self.owned, self.pages = owned, 0

    def new_page(self):
        if self.owned and self.pages:
            raise RuntimeError("Please use browser.new_context()")
        self.pages += 1
        login = type("Response", (), {"ok": True})
        request = type("Request", (), {"post": lambda self, url, form: login()})
        return type("Page", (), {"context": self, "request": request()})()


class FakeBrowser:
    def new_context(self):
        return FakeContext()

    def new_page(self):
        return FakeContext(owned=True).new_page()

    def close(self):
        pass


class TestBrowserSession(unittest.TestCase):
    def test_every_persona_page_opens_in_the_signed_in_context(self):
        chromium = type("Chromium", (), {"launch": lambda self, **options: FakeBrowser()})
        playwright = type("Playwright", (), {"chromium": chromium()})()
        api = types.ModuleType("playwright.sync_api")
        api.sync_playwright = lambda: contextlib.nullcontext(playwright)
        check = viewer()
        opened = []
        check.wait_for_server = check.check_viewer = check.check_large_download = lambda *args: None
        check.document_name = lambda *args: "DOC"
        check.check_page = lambda page, base, route, methods: opened.append(page.context)
        with mock.patch.dict(sys.modules, {"playwright": types.ModuleType("playwright"),
                                           "playwright.sync_api": api}), \
                mock.patch.dict(os.environ, {"ADMIN_PASSWORD": "synthetic"}), \
                contextlib.redirect_stdout(io.StringIO()):
            check.main("http://x")
        self.assertEqual(len(opened), len(list(check.fixed_pages())))
        self.assertEqual(len(set(map(id, opened))), 1)


class TestScript(unittest.TestCase):
    def setUp(self):
        self.text = SCRIPT.read_text()

    def test_is_valid_shell(self):
        subprocess.run(["sh", "-n", str(SCRIPT)], check=True)

    def test_runs_every_step_in_order_and_always_drops_its_site(self):
        steps = ["new-site", "install-app erpnext", "install-app chatnext_plm",
                 "bench_check.setup_site", "migrate", "migrate", "build --app chatnext_plm",
                 "bench_check.setup_profile", "bench_check.invite", "generate_demo_data", "bench_check.records",
                 "bench_check.release", "bench_check.controller_link", "bench worker", "bench_check.synced",
                 "bench_check.replace_sub_assembly", "bench worker", "bench_check.sub_assembly_replaced",
                 "bench_check.cad_preview", "bench_check.large_cad", "serve --port",
                 "scripts/viewer_check.py", "bench_check.downloads_logged",
                 "bench_check.sample_data", "uninstall-app chatnext_plm"]
        at = 0
        for step in steps:
            at = self.text.index(step, at) + len(step)
        self.assertIn("trap cleanup EXIT", self.text)
        self.assertIn("drop-site", self.text)

    def test_an_upgrade_installs_the_base_then_migrates_to_the_commit_under_test(self):
        steps = ['checkout -q "$UPGRADE_FROM"', "install-app chatnext_plm", "generate_demo_data",
                 'checkout -q "$HEAD_REF"', "site migrate"]
        at = self.text.index("trap cleanup EXIT")
        for step in steps:
            at = self.text.index(step, at) + len(step)
        cleanup = self.text[self.text.index("cleanup() {"):self.text.index("trap cleanup EXIT")]
        self.assertIn('checkout -q "$HEAD_REF"', cleanup)

    def test_a_skipped_browser_check_is_named_in_the_result(self):
        self.assertIn('[ "${BROWSER_CHECKS:-}" = 1 ]', self.text)
        workflow = (ROOT / "docs" / "design" / "release-workflow.yml").read_text()
        self.assertIn('BROWSER_CHECKS="$BROWSER_CHECKS"', workflow)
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
