# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The engineer finds and creates parts on their own screens, without the desk."""
import unittest

from chatnext_plm.logic import persona
from tests.fake_frappe import FrappeTest
from tests.test_change_screens import blocks, page_of, resources, scripts


def texts(page):
    return [b.get("componentProps", {}).get("text") for b in blocks(page)]


class TestPartSearchPage(unittest.TestCase):
    def setUp(self):
        self.page = page_of("plm-parts")

    def test_searches_every_revision_as_it_is_typed(self):
        self.assertEqual(self.page["route"], "/parts")
        self.assertEqual(resources(self.page)["parts"], (
            "chatnext_plm.api.engineer.search_parts", '{"text": "{{ search }}"}'))

    def test_is_a_table_opening_the_part_page(self):
        for column in ("Part", "Rev", "State", "Unit", "Released"):
            self.assertIn(column, texts(self.page))
        self.assertTrue(any("/plm/part/" in s for s in scripts(self.page)))


class TestNewPartPage(unittest.TestCase):
    def setUp(self):
        self.page = page_of("plm-new-part")

    def test_saves_and_opens_the_new_part(self):
        self.assertEqual(self.page["route"], "/new-part")
        create = next(s for s in scripts(self.page) if "engineer.save_part" in s)
        for field in ("part_number", "title", "stock_uom", "item_group", "description"):
            self.assertIn(field, create)
        self.assertIn("/plm/part/", create)

    def test_says_when_the_item_group_is_needed(self):
        labels = [b.get("componentProps", {}).get("label") for b in blocks(self.page)]
        self.assertIn("Item group (needed before review)", labels)

    def test_a_missing_title_is_said_under_the_field(self):
        title = next(b["componentProps"] for b in blocks(self.page)
                     if b.get("componentProps", {}).get("label") == "Title")
        self.assertTrue(title["required"])
        self.assertEqual(title["error"], "{{ tried && !title.trim() ? 'Enter a title' : '' }}")
        create = next(s for s in scripts(self.page) if "engineer.save_part" in s)
        self.assertTrue(create.startswith("if (!title.value.trim()) { tried.value = '1' } else"))


class TestPartPageFacts(unittest.TestCase):
    def test_an_empty_item_group_leaves_no_separator(self):
        facts = next(t for t in texts(page_of("plm-part")) if t and t.startswith("Rev {{"))
        self.assertIn("part?.item_group, part.data?.part?.stock_uom].filter(Boolean).join(' · ')", facts)


class TestHomeLeadsThere(unittest.TestCase):
    def test_no_desk_form_to_start_or_find_a_part(self):
        opened = " ".join(scripts(page_of("plm-engineer-home")))
        self.assertIn("/plm/new-part", opened)
        menu = persona.navigation(["PLM Engineer"], ["PLM Item Revision"])
        self.assertIn("/plm/parts", [i["route"] for i in menu])  # the side bar finds a part
        self.assertNotIn("/desk/plm-item-revision", opened)


class TestApi(FrappeTest):
    def setUp(self):
        super().setUp()
        self.frappe.roles = ["PLM Engineer"]
        self.frappe.tables.update({
            "UOM": [{"name": "Nos", "enabled": 1}, {"name": "Old", "enabled": 0}],
            "Item Group": [{"name": "Raw", "is_group": 0}, {"name": "All", "is_group": 1}],
            "PLM Part Class": [
                {"name": "Hardware"},
                {"name": "Fastener", "parent_plm_part_class": "Hardware"}],
            "PLM Part Class Attribute": [
                {"parent": "Hardware", "parenttype": "PLM Part Class",
                 "attribute_name": "Material", "attribute_type": "Data"},
                {"parent": "Fastener", "parenttype": "PLM Part Class",
                 "attribute_name": "Length", "attribute_type": "Float"}]})
        self.api = self.load("api.engineer")

    def test_offers_usable_units_and_item_groups(self):
        self.assertEqual(self.api.get_new_part_options(),
                         {"units": ["Nos"], "item_groups": ["Raw"], "classes": ["Hardware", "Fastener"]})

    def test_gives_the_attributes_of_a_class_with_the_inherited_ones(self):
        self.assertEqual([(row["attribute_name"], row["attribute_type"])
                          for row in self.api.get_class_attributes("Fastener")],
                         [("Material", "Data"), ("Length", "Float")])

    def test_a_filter_is_not_a_class_name(self):
        with self.assertRaises(Exception):
            self.api.get_class_attributes({"is_group": 0})

    def test_only_an_engineer_may_ask(self):
        self.frappe.roles = ["PLM Viewer"]
        with self.assertRaises(self.frappe.PermissionError):
            self.api.get_new_part_options()


class TestNextStepNote(unittest.TestCase):
    def test_the_next_step_is_an_alert(self):
        notes = [b for b in blocks(page_of("plm-part")) if b["componentName"] == "Alert"
                 and b["componentProps"]["title"] == "Next step"]
        for note in notes:
            self.assertEqual(note["componentProps"], {
                "title": "Next step", "description": "{{ part.data?.next_step }}", "theme": "amber"})
            self.assertEqual(note["visibilityCondition"], "part.data?.next_step")

    def test_on_phones_it_stands_under_the_state_and_only_there(self):
        def is_note(block):
            return (block.get("componentProps") or {}).get("title") == "Next step"

        found = list(blocks(page_of("plm-part")))
        head, = [b for b in found if any(is_note(n) for c in b.get("children") or []
                                         if c.get("blockName") == "phone-copy" for n in c.get("children") or [])]
        state, phone = head["children"][:2]
        self.assertEqual(state["children"][0]["componentName"], "Badge")
        self.assertEqual((phone["baseStyles"]["display"], phone["mobileStyles"]["display"]), ("none", "flex"))
        desktop, = [b for b in found if is_note(b) and b not in phone["children"]]
        self.assertEqual(desktop["mobileStyles"]["display"], "none")


if __name__ == "__main__":
    unittest.main()
