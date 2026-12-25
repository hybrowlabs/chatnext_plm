# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""#636: one failed request shows one red alert, however many lists read it."""
import unittest

from tests.test_part_page import page_of
from tests.test_portal_pages import pages
from tests.test_studio_app import blocks


def alerts(block, conditions=()):
    """Each load alert under the block, with the conditions of the blocks around it."""
    condition = block.get("visibilityCondition") or ""
    if block["componentName"] == "Alert" and condition.endswith(".error"):
        yield condition, block["componentProps"]["title"], frozenset(conditions)
    around = (*conditions, condition) if condition else conditions
    slots = [b for slot in (block.get("componentSlots") or {}).values()
             for b in slot["slotContent"] if isinstance(b, dict)]
    for child in [*block.get("children", []), *slots]:
        yield from alerts(child, around)


class TestOneAlert(unittest.TestCase):
    def test_no_alert_shows_beside_another_for_the_same_request(self):
        for page in pages().values():
            found = list(alerts(page["blocks"][0]))
            for i, (source, _, around) in enumerate(found):
                for other, _, wider in found[:i]:
                    self.assertFalse(other == source and wider <= around,
                                     "%s repeats %s" % (page["route"], source))

    def test_every_request_that_had_an_alert_keeps_one(self):
        for name in ("plm-engineer-home", "plm-manager-home", "plm-quality-home", "plm-review", "plm-part"):
            self.assertTrue(list(alerts(page_of(name)["blocks"][0])), name)

    def test_a_list_without_its_alert_hides_while_its_data_is_missing(self):
        # Otherwise its heading would stand over nothing. After a failed reload the rows stay.
        hidden = [b for b in blocks(page_of("plm-change"))
                  if b.get("visibilityCondition") == "!(change.error && !change.data)"]
        self.assertEqual(len(hidden), 3)  # impact, items, approvals

    def test_an_alert_standing_for_several_lists_says_so(self):
        titles = {title for source, title, _ in alerts(page_of("plm-engineer-home")["blocks"][0])
                  if source == "work.error"}
        self.assertEqual(titles, {"Could not load these lists"})

    def test_a_second_sentence_is_a_description(self):
        # An Alert without a description is one line, and a phone cuts it short.
        for page in pages().values():
            for block in blocks(page):
                if block.get("componentName") == "Alert":
                    self.assertNotIn(". ", block["componentProps"]["title"], page["route"])


if __name__ == "__main__":
    unittest.main()
