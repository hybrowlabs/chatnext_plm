# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""The engineer edits a Draft revision's BOM on their own screen, without the desk."""
import unittest

from tests.test_change_screens import blocks, conditions, page_of, resources, scripts


class TestBomEditor(unittest.TestCase):
    def setUp(self):
        self.page = page_of("plm-bom-editor")

    def test_reads_the_bom_and_searches_components(self):
        self.assertEqual(self.page["route"], "/bom/:name")
        found = resources(self.page)
        self.assertEqual(found["bom"][0], "chatnext_plm.api.engineer.get_bom")
        self.assertEqual(found["components"][0], "chatnext_plm.api.engineer.search_components")

    def test_adds_removes_and_changes_quantity(self):
        saves = [s for s in scripts(self.page) if "engineer.save_bom" in s]
        self.assertEqual(len(saves), 3)
        for script in saves:
            self.assertIn("bom.data", script)
        self.assertNotIn("/desk/", " ".join(scripts(self.page)))

    def test_no_second_edit_until_the_first_is_reloaded(self):
        for script in (s for s in scripts(self.page) if "engineer.save_bom" in s):
            self.assertIn("saving.value = '1'", script)
            self.assertIn(".then(() => bom.reload())", script)
            self.assertIn(".finally(() => { saving.value = '' })", script)
            self.assertIn("modified: bom.data?.modified || ''", script)
        self.assertGreaterEqual(sum("!saving" in c for c in conditions(self.page)), 2)

    def test_asks_in_a_dialog_before_a_second_line_of_the_same_component(self):
        (add,) = [s for s in scripts(self.page) if "Number(add_qty.value)" in s]
        self.assertIn("l.component === item.name", add)
        self.assertIn("l.component_type === item.component_type", add)
        self.assertIn("dialog.confirm({title: 'Add a second line?'", add)
        self.assertIn("onConfirm: () => Promise.resolve().then(add)", add)
        self.assertIn("} else { add() }", add)
        self.assertNotIn("window.confirm", add)

    def test_a_released_bom_offers_no_edits(self):
        found = " ".join(conditions(self.page))
        self.assertIn("!bom.data?.state || bom.data.state === 'Draft'", found)

    def test_a_line_shows_its_scrap_and_what_changed(self):
        texts = [b["componentProps"].get("text", "") for b in blocks(self.page)
                 if b["componentName"] == "TextBlock"]
        self.assertIn("Scrap %", texts)
        self.assertIn("{{ item.scrap_percent || 0 }}", texts)
        # Once in the header, once on the phone's card, where a lone badge would explain nothing.
        self.assertEqual(sum("Compared with" in t for t in texts), 2)

    def test_components_that_are_gone_are_named(self):
        note, = [b for b in blocks(self.page) if b["componentName"] == "Alert"
                 and b["componentProps"]["title"].startswith("Removed since")]
        self.assertIn("bom.data?.removed", note["componentProps"]["description"])
        self.assertEqual(note["visibilityCondition"], "bom.data?.removed?.length")

    def test_the_comparison_opens_once_there_is_something_to_compare(self):
        button, = [b for b in blocks(self.page)
                   if b.get("componentProps", {}).get("label") == "Compare BOM"]
        self.assertIn("/compare/", button["componentEvents"]["click"]["script"])
        self.assertEqual(button["visibilityCondition"], "bom.data?.name && bom.data.previous")


class TestAllLevels(unittest.TestCase):
    def setUp(self):
        self.page = page_of("plm-bom-editor")

    def test_the_button_opens_the_whole_structure_where_there_is_one(self):
        button, = [b for b in blocks(self.page)
                   if b.get("componentProps", {}).get("label") == "Show all levels"]
        self.assertEqual(button["visibilityCondition"], "bom.data?.deeper")
        self.assertIn("all_levels.value = true", button["componentEvents"]["click"]["script"])
        dialog, = [b for b in blocks(self.page) if b["componentName"] == "Dialog"
                   and b["componentProps"]["modelValue"]["name"] == "all_levels"]
        indents = [b.get("baseStyles", {}).get("paddingLeft", "") for b in blocks({"blocks": [dialog]})]
        # The indent stops at 100px, or a deep part's name leaves its column (#732).
        self.assertIn("{{ Math.min(item.level - 1, 5) * 20 + 'px' }}", indents)

    def test_a_long_list_can_be_closed_at_its_end(self):
        dialog, = [b for b in blocks(self.page) if b["componentName"] == "Dialog"
                   and b["componentProps"]["modelValue"]["name"] == "all_levels"]
        last = list(blocks({"blocks": [dialog]}))[-1]
        self.assertEqual(last["componentProps"]["label"], "Close")
        self.assertIn("all_levels.value = false", last["componentEvents"]["click"]["script"])

    def test_the_structure_is_read_only_while_it_is_shown(self):
        method, params = resources(self.page)["levels"]
        self.assertEqual(method, "chatnext_plm.api.engineer.get_bom_levels")
        self.assertIn("all_levels ? route.params.name : ''", str(params))

    def test_the_dialog_says_where_a_long_list_stops(self):
        note, = [b for b in blocks(self.page) if b["componentName"] == "Alert"
                 and b["componentProps"].get("description") == "{{ levels.data?.note }}"]
        self.assertEqual(note["visibilityCondition"], "levels.data?.note")

    def test_a_structure_the_server_refuses_gives_its_reason_and_no_retry(self):
        [refused] = [b for b in blocks(self.page) if b["componentName"] == "Alert"
                     and b.get("visibilityCondition") == "levels.error"]
        self.assertIn("levels.error.messages?.[0]", refused["componentProps"]["title"])
        [retry] = refused["componentSlots"]["actions"]["slotContent"]
        self.assertEqual(retry["visibilityCondition"], "levels.error?.exc_type !== 'ValidationError'")


class TestBuiltInControls(unittest.TestCase):
    def setUp(self):
        self.blocks = list(blocks(page_of("plm-bom-editor")))

    def test_each_quantity_input_has_its_own_label(self):
        labels = {b["componentProps"]["modelValue"]["name"]: b["componentProps"].get("label")
                  for b in self.blocks if b["componentName"] == "TextInput"}
        self.assertEqual((labels["line_qty"], labels["add_qty"]), ("New quantity", "Quantity to add"))

    def test_breadcrumbs_lead_back_to_the_part(self):
        crumbs, = [b for b in self.blocks if b["componentName"] == "Breadcrumbs"]
        self.assertIn("'/part/' + route.params.name", crumbs["componentProps"]["items"])
        self.assertNotIn("Back", [b.get("componentProps", {}).get("label") for b in self.blocks])

    def test_the_picker_is_a_dialog_opened_from_add_component(self):
        (dialog,) = [b for b in self.blocks if b["componentName"] == "Dialog"
                     and b["componentProps"]["title"] == "Add a component"]
        self.assertEqual(dialog["componentProps"]["modelValue"], {"$type": "variable", "name": "picking"})
        (button,) = [b for b in self.blocks if b.get("componentProps", {}).get("label") == "Add component"]
        self.assertIn("picking.value = true", button["componentEvents"]["click"]["script"])
        self.assertIn("bom.data.state === 'Draft'", button["visibilityCondition"])
        inside = [b.get("componentProps", {}).get("placeholder") for b in blocks({"blocks": [dialog]})]
        self.assertIn("Search parts to add", inside)

    def test_parts_are_listed_only_after_typing(self):
        self.assertIn("search.trim()", [b.get("visibilityCondition") for b in self.blocks])

    def test_the_locked_note_is_an_alert(self):
        (note,) = [b for b in self.blocks if b["componentName"] == "Alert"
                   and b["componentProps"]["title"].startswith("This BOM")]
        self.assertIn("This BOM is {{ bom.data?.state }}", note["componentProps"]["title"])
        self.assertIn("!== 'Draft'", note["visibilityCondition"])


class TestPartPageLeadsThere(unittest.TestCase):
    def test_edit_bom_is_on_a_draft_part_but_not_while_a_bom_left_behind_is_locked(self):
        button = next(b for b in blocks(page_of("plm-part"))
                      if b.get("componentProps", {}).get("label") == "Edit BOM")
        self.assertIn("/plm/bom/", button["componentEvents"]["click"]["script"])
        self.assertEqual(button["visibilityCondition"],
                         "bom.data?.left_behind ? part.data?.is_engineer "
                         "&& bom.data.state === 'Draft' : part.data?.can_raise_change")


if __name__ == "__main__":
    unittest.main()
