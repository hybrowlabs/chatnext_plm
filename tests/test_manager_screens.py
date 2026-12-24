# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""The PLM Manager's Today and Release screens."""
import unittest

from tests.test_part_page import page_of
from tests.test_studio_app import blocks, scripts


class Screen(unittest.TestCase):
    name = None

    def setUp(self):
        self.page = page_of(self.name)
        self.all = list(blocks(self.page))
        self.data = [b["componentProps"]["data"] for b in self.all if b["componentName"] == "Repeater"]
        self.resources = {r["resource_name"]: (r["url"], r.get("params")) for r in self.page["resources"]}

    def button(self, label):
        return next(b for b in self.all if b["componentName"] == "Button"
                    and b["componentProps"]["label"] == label)


class TestToday(Screen):
    name = "plm-manager-home"

    def test_shows_what_only_a_manager_can_move(self):
        self.assertEqual(self.resources["today"][0], "chatnext_plm.api.manager.get_today")
        for rows in ("today.data?.ready", "today.data?.in_review", "stuck.data"):
            self.assertIn("{{ %s || [] }}" % rows, self.data)
        values = [b["componentProps"]["value"] for b in self.all if b["componentName"] == "NumberCard"]
        self.assertEqual(values, ["{{ today.data?.counts?.%s ?? 0 }}" % k
                                  for k in ("ready", "stuck", "failed_syncs")])

    def test_a_ready_change_opens_the_release_screen(self):
        script = self.button("Check and release")["componentEvents"]["click"]["script"]
        self.assertIn("'/plm/release/' + encodeURIComponent(dataItem.name)", script)

    def test_a_submitted_part_or_bom_opens(self):
        self.assertIn("PLM Item Revision", self.button("Open part")["visibilityCondition"])
        self.assertIn("PLM BOM", self.button("Open BOM")["visibilityCondition"])


class TestRelease(Screen):
    name = "plm-release"

    def test_reads_the_change_named_in_the_address(self):
        self.assertEqual(self.page["route"], "/release/:name")
        self.assertEqual(self.resources["preview"],
                         ("chatnext_plm.api.manager.get_release_preview",
                          '{"eco": "{{ route.params.name }}"}'))
        for rows in ("preview.data?.changes", "preview.data?.checks"):
            self.assertIn("{{ %s || [] }}" % rows, self.data)

    def test_release_runs_the_workflow_action_after_a_confirmation(self):
        button = self.button("Release now")
        self.assertEqual(button["visibilityCondition"], "preview.data?.can_release")
        script = button["componentEvents"]["click"]["script"]
        self.assertTrue(script.startswith("if (window.confirm("))
        for part in ("frappe.model.workflow.apply_workflow", "doctype: 'PLM ECO'",
                     "action: 'Release'", "preview.reload()"):
            self.assertIn(part, script)

    def test_says_what_stops_a_release(self):
        text = [b for b in self.all if "preview.data?.blockers" in str(b.get("componentProps"))]
        self.assertTrue(text)
        self.assertIn("Released", text[0]["visibilityCondition"])

    def test_only_the_release_button_writes(self):
        self.assertEqual(len([s for s in scripts(self.page) if "apply_workflow" in s]), 1)


if __name__ == "__main__":
    unittest.main()
