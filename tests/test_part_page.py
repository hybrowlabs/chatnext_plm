# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""One part page, shared by every role that may read parts."""
import unittest

from chatnext_plm.logic import persona
from tests.test_studio_app import blocks, pages, scripts


def page_of(name):
    return next(p for p in pages().values() if p["page_name"] == name)


def blocks_under(block):
    yield block
    for child in block.get("children", []):
        yield from blocks_under(child)


class TestPartPage(unittest.TestCase):
    def setUp(self):
        self.page = page_of("plm-part")
        self.all = list(blocks(self.page))
        self.conditions = [b.get("visibilityCondition", "") for b in self.all]
        self.texts = " ".join(b["componentProps"]["text"] for b in self.all
                              if b["componentName"] == "TextBlock")
        self.data = " ".join(b["componentProps"].get("data") or b["componentProps"]["items"]
                             for b in self.all if b["componentName"] in ("Repeater", "ListRows"))

    def test_it_reads_the_revision_named_in_the_address(self):
        self.assertEqual(self.page["route"], "/part/:name")
        params = {r["resource_name"]: (r["url"], r.get("params")) for r in self.page["resources"]}
        self.assertEqual(params["part"], ("chatnext_plm.api.engineer.get_part",
                                          '{"name": "{{ route.params.name }}"}'))
        self.assertEqual(params["bom"], ("chatnext_plm.api.engineer.get_bom",
                                         '{"item_revision": "{{ route.params.name }}"}'))

    def test_tabs_show_one_section_at_a_time(self):
        tabs = next(b for b in self.all if b["componentName"] == "TabButtons")
        self.assertEqual(tabs["componentProps"]["modelValue"], {"$type": "variable", "name": "tab"})
        values = [o["value"] for o in tabs["componentProps"]["options"]]
        self.assertEqual(values, ["BOM", "Changes", "Documents", "Used in"])
        for value in values:
            self.assertIn("tab === '%s'" % value, self.conditions)
        self.assertIn(("tab", '"BOM"'), [(v["variable_name"], v["initial_value"])
                                         for v in self.page["variables"]])

    def test_history_stands_beside_the_tabs_with_the_next_step(self):
        side = next(b for b in self.all
                    if b.get("baseStyles", {}).get("width") == "320px")
        names = [b["componentName"] for b in blocks_under(side)]
        self.assertIn("Alert", names)
        self.assertIn("List", names)

    def test_breadcrumbs_lead_back_to_the_parts(self):
        crumbs, = [b for b in self.all if b["componentName"] == "Breadcrumbs"]
        self.assertIn("route: '/parts'", crumbs["componentProps"]["items"])
        self.assertNotIn("window.history.back()", " ".join(scripts(self.page)))

    def test_each_section_lists_its_rows(self):
        for rows in ("bom.data?.lines", "bom.data?.changes", "part.data?.documents",
                     "part.data?.history", "part.data?.where_used"):
            self.assertIn(rows, self.data)

    def test_bom_changes_can_be_filtered(self):
        options = [o["value"] for b in self.all if b["componentName"] == "TabButtons"
                   for o in b["componentProps"]["options"]]
        for value in ("All", "Added", "Removed", "Changed"):
            self.assertIn(value, options)
        self.assertIn("startsWith(change)", self.data)

    def test_it_says_when_the_role_has_no_boms(self):
        self.assertIn("part.fetched && part.data?.where_used === null", self.conditions)

    def test_other_revisions_and_assemblies_open_on_the_same_page(self):
        found = " ".join(scripts(self.page))
        self.assertIn("'/plm/part/' + encodeURIComponent(dataItem.name)", found)
        self.assertIn("'/plm/part/' + encodeURIComponent(dataItem.parent)", found)

    def test_persona_pages_open_parts_here(self):
        for key, field in (("viewer", "name"), ("engineer", "name")):
            found = " ".join(scripts(page_of(persona.BY_KEY[key].home_page)))
            self.assertIn("'/plm/part/' + encodeURIComponent(dataItem.%s)" % field, found, key)
            self.assertNotIn("'/desk/plm-item-revision/'", found, key)


if __name__ == "__main__":
    unittest.main()
