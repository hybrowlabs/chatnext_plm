# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""The engineer's pages to raise a change and follow it (#431)."""
import unittest

from tests.test_part_page import page_of
from tests.test_studio_app import blocks, scripts

RAISE = "'/plm/new-change/' + encodeURIComponent(%s)"
STATUS = "'/plm/change/' + encodeURIComponent(%s)"


def resources(page):
    return {r["resource_name"]: (r["url"], r.get("params")) for r in page["resources"]}


def conditions(page):
    return [b.get("visibilityCondition", "") for b in blocks(page)]


class TestRaiseChangePage(unittest.TestCase):
    def setUp(self):
        self.page = page_of("plm-new-change")

    def test_it_reads_the_revision_named_in_the_address(self):
        self.assertEqual(self.page["route"], "/new-change/:name")
        self.assertEqual(resources(self.page)["options"], (
            "chatnext_plm.api.engineer.get_change_options",
            '{"item_revision": "{{ route.params.name }}"}'))

    def test_it_saves_a_draft_or_submits_then_opens_the_change(self):
        sends = [s for s in scripts(self.page) if "engineer.create_change" in s]
        self.assertEqual(sorted("submit: 1" in s for s in sends), [False, True])
        for script in sends:
            for value in ("title.value", "eco_type.value", "reason.value", "effective_date.value",
                          "route.params.name", STATUS % "eco"):
                self.assertIn(value, script)

    def test_the_form_gives_way_to_the_open_change(self):
        self.assertIn("options.data?.can_raise", conditions(self.page))
        self.assertIn("options.data?.open_change", conditions(self.page))
        self.assertTrue(any(STATUS % "options.data.open_change" in s for s in scripts(self.page)))


    def test_without_a_change_type_it_says_so_above_the_form(self):
        texts = {b.get("componentProps", {}).get("title"): b.get("visibilityCondition")
                 for b in blocks(self.page)}
        self.assertEqual(texts["No change type exists. Ask a PLM Manager to add one."],
                         "options.data?.can_raise && !options.data.types.length")


class TestChangePage(unittest.TestCase):
    def setUp(self):
        self.page = page_of("plm-change")

    def test_it_reads_the_change_named_in_the_address(self):
        self.assertEqual(self.page["route"], "/change/:name")
        self.assertEqual(resources(self.page)["change"], (
            "chatnext_plm.api.engineer.get_change", '{"eco": "{{ route.params.name }}"}'))

    def test_it_shows_who_decided_and_why_it_was_rejected(self):
        self.assertIn("change.data?.rejection", conditions(self.page))
        data = " ".join(b["componentProps"]["data"] for b in blocks(self.page)
                        if b["componentName"] == "Repeater")
        self.assertIn("change.data?.approvals", data)
        self.assertIn("change.data?.items", data)

    def test_a_draft_can_be_submitted(self):
        self.assertIn("change.data?.can_submit", conditions(self.page))
        self.assertTrue(any("engineer.submit_change" in s for s in scripts(self.page)))


    def test_a_change_that_does_not_load_says_so_once(self):
        lists = [b for b in blocks(self.page) if b.get("visibilityCondition") == "!change.error"]
        self.assertEqual(len(lists), 2)


class TestWayIn(unittest.TestCase):
    def test_the_home_page_leads_to_both_pages(self):
        home = " ".join(scripts(page_of("plm-engineer-home")))
        self.assertIn(RAISE % "dataItem.name", home)
        self.assertIn(STATUS % "dataItem.name", home)

    def test_a_draft_part_offers_to_raise_a_change(self):
        page = page_of("plm-part")
        self.assertIn("part.data?.can_raise_change", conditions(page))
        self.assertTrue(any(RAISE % "route.params.name" in s for s in scripts(page)))
