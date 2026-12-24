# Copyright (c) 2026, Hybrowlabs and contributors
# License: GNU Affero General Public License v3.0 or later. See LICENSE.
"""#561: desktop lists use the page width, one line per row, and the row opens the record."""
import json
import unittest

from tests.test_portal_pages import named, pages


def page_at(route):
    (page,) = [p for p in pages().values() if p["route"] == route]
    return page


class TestPageWidth(unittest.TestCase):
    def test_the_body_stretches_instead_of_shrinking_to_its_content(self):
        for page in pages().values():
            for body in [b for b in named(page, "div") if b.get("blockName") == "content"]:
                self.assertEqual(body["baseStyles"].get("width"), "100%", page["route"])
                self.assertNotIn("margin", body["baseStyles"], page["route"])


class TestScheduleTable(unittest.TestCase):
    def setUp(self):
        (self.table,) = named(page_at("/schedule"), "List")

    def test_each_fact_has_its_own_column(self):
        labels = [b["componentProps"]["text"]
                  for head in named_in(self.table, "ListHeaderCell")
                  for b in named_in(head, "TextBlock")]
        self.assertEqual(labels, ["Change", "State", "Raised by", "Submitted",
                                  "Decision or effective"])
        self.assertNotIn(" · ", json.dumps(self.table))

    def test_the_row_opens_the_change(self):
        (row,) = named_in(self.table, "ListRow")
        self.assertIn("encodeURIComponent(item.name)", row["componentEvents"]["click"]["script"])
        self.assertEqual(named_in(self.table, "Button"), [])


class TestChangesTable(unittest.TestCase):
    def test_the_row_opens_the_change(self):
        table = named(page_at("/changes"), "List")[0]
        (row,) = named_in(table, "ListRow")
        self.assertIn("encodeURIComponent(item.name)", row["componentEvents"]["click"]["script"])
        self.assertEqual(named_in(table, "Button"), [])


def named_in(block, name):
    found = [block] if block.get("componentName") == name else []
    children = list(block.get("children") or [])
    for slot in (block.get("componentSlots") or {}).values():
        children += slot["slotContent"]
    for child in children:
        found += named_in(child, name)
    return found


if __name__ == "__main__":
    unittest.main()
