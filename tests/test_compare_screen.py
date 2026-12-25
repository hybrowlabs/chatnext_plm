# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""The engineer compares a BOM with the previous revision on their own screen (#482)."""
import unittest

from tests.test_change_screens import blocks, page_of, resources, scripts


class TestCompareScreen(unittest.TestCase):
    def setUp(self):
        self.page = page_of("plm-compare")

    def test_reads_the_revision_of_the_route(self):
        self.assertEqual(self.page["route"], "/compare/:name")
        self.assertEqual(resources(self.page)["compare"], (
            "chatnext_plm.api.engineer.get_compare",
            '{"item_revision": "{{ route.params.name }}"}'))

    def test_filters_the_lines_and_shows_the_model(self):
        components = [b["componentName"] for b in blocks(self.page)]
        self.assertIn("TabButtons", components)
        self.assertIn("CadView", components)
        self.assertIn("show === 'All'", str(self.page))

    def test_the_model_switches_between_the_revisions(self):
        with open("studio/plm/components/CadView.vue") as handle:
            viewer = handle.read()
        self.assertIn('<div v-if="groups.length" class="switch">', viewer)
        self.assertIn('(d.group || "") === group.value', viewer)

    def test_a_click_on_a_line_picks_it_for_the_model(self):
        viewer, = [b for b in blocks(self.page) if b["componentName"] == "CadView"]
        self.assertEqual(viewer["componentProps"]["selected"], "{{ line }}")
        self.assertEqual(viewer["componentProps"]["lines"], "{{ compare.data?.rows || [] }}")
        self.assertIn("line.value = line.value === item.component ? '' : item.component",
                      scripts(self.page))
        row, = [b for b in blocks(self.page) if b["componentName"] == "ListRow"]
        self.assertIn("line === item.component", row["baseStyles"]["backgroundColor"])

    def test_the_part_page_opens_it(self):
        self.assertIn("/plm/compare/", " ".join(scripts(page_of("plm-part"))))


if __name__ == "__main__":
    unittest.main()
