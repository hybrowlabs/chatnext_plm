# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""The model stands open on the part page, drawn by the same viewers as the desk form."""
import os
import re
import unittest

from chatnext_plm.logic import cad, persona
from tests.test_part_page import page_of
from tests.test_studio_app import APP_DIR, ROOT, blocks, whitelisted

COMPONENT = os.path.join(APP_DIR, "components", "CadView.vue")


def source():
    with open(COMPONENT) as handle:
        return handle.read()


class TestModelView(unittest.TestCase):
    def test_the_viewer_stands_above_the_tabs(self):
        names = [b["componentName"] for b in blocks(page_of("plm-part"))]
        self.assertEqual(names.count("CadView"), 1)
        self.assertLess(names.index("CadView"), names.index("TabButtons"))
        found = [b for b in blocks(page_of("plm-part")) if b["componentName"] == "CadView"]
        # Studio builds the .vue file only for blocks carrying this flag.
        self.assertTrue(found[0]["isCustomVueComponent"])
        self.assertEqual(found[0]["componentProps"], {"documents": "{{ part.data?.documents || [] }}"})

    def test_the_first_model_opens_without_a_click(self):
        self.assertIn("show(files.value[0]?.name), { immediate: true })", source())

    def test_each_view_button_has_a_camera_position(self):
        offered = re.search(r"const VIEWS = \[(.+)\]", source()).group(1)
        with open(os.path.join(ROOT, "chatnext_plm", "public", "js", "cad_3d.bundle.js")) as handle:
            known = re.search(r"const VIEWS = \{(.+)\}", handle.read()).group(1)
        self.assertEqual([v.lower() for v in re.findall(r'"(\w+)"', offered)], re.findall(r"(\w+): \[", known))

    def test_it_offers_every_format_the_server_can_preview(self):
        offered = re.search(r"const CAD = /\\\.\(([a-z|]+)\)\$/i", source()).group(1)
        self.assertEqual(set(offered.split("|")), set(cad.EXTENSIONS))

    def test_it_reads_through_the_permission_checked_preview(self):
        methods = re.findall(r'"(chatnext_plm\.api\.[a-z_.]+)"', source())
        self.assertEqual(methods, ["chatnext_plm.api.cad.get_preview"])
        self.assertTrue(whitelisted(methods[0]))

    def test_the_reviewer_and_the_supplier_see_the_model(self):
        for name, preview in (("plm-review", None), (persona.BY_KEY["supplier"].home_page,
                                                     "chatnext_plm.api.supplier.get_preview")):
            found, = [b for b in blocks(page_of(name)) if b["componentName"] == "CadView"]
            self.assertTrue(found["isCustomVueComponent"])
            self.assertEqual(found["componentProps"].get("preview"), preview)
            self.assertTrue(preview is None or whitelisted(preview))

    def test_it_reuses_the_desk_viewers(self):
        imports = re.findall(r'import\("(\.[^"]+)"\)', source())
        self.assertEqual(sorted(os.path.basename(p) for p in imports),
                         ["cad_3d.bundle.js", "cad_dxf.bundle.js", "cad_viewer.js"])
        for path in imports:
            target = os.path.normpath(os.path.join(os.path.dirname(COMPONENT), path))
            self.assertTrue(os.path.isfile(target), path)
            self.assertTrue(target.startswith(os.path.join(ROOT, "chatnext_plm", "public")))

    def test_the_canvas_viewer_is_found_however_it_was_bundled(self):
        self.assertIn("window.chatnext_plm_cad || module.default", source())

    def test_it_shows_the_error_that_was_raised_as_text(self):
        # Earlier server messages can precede it, and they carry HTML.
        self.assertIn("e.messages?.filter(Boolean).at(-1)", source())
        self.assertIn('.replace(/<[^>]*>/g, "")', source())

    def test_it_releases_the_drawing_context(self):
        self.assertIn("onBeforeUnmount", source())


if __name__ == "__main__":
    unittest.main()
